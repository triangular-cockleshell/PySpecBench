from functional_tests.P028._common import json_chain
import json
import pathlib

import pytest

from functional_tests.shared.jsonutil import json_equal, assert_matches

from functional_tests.shared.case_runner import load_cases

_PUBLIC_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "public_cases.json")
_HIDDEN_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")

PUBLIC = [c["input"] for c in _PUBLIC_CASES if c.get("expect_error") is None]
HIDDEN = [c["input"] for c in _HIDDEN_CASES if c.get("expect_error") is None]
ALL_INPUTS = PUBLIC + HIDDEN
ERROR_CASES = [c for c in _PUBLIC_CASES + _HIDDEN_CASES if c.get("expect_error")]

RESUME_INPUT = {
    "records": [
        {"id": f"r{i}", "value": i % 7, "type": "t"} for i in range(4)
    ],
    "config": {
        "chunk_size": 2,
        "stages": [
            {"name": "keep", "type": "filter", "rule": {"field": "value", "op": ">", "value": 0}},
            {"name": "bump", "type": "map", "rules": [{"field": "value", "op": "add", "amount": 1}]},
            {"name": "dedupe", "type": "dedup", "key_field": "id"},
            {"name": "totals", "type": "aggregate", "group_by": ["type"], "aggregations": [{"field": "value", "func": "sum"}]},
        ],
        "retry": {"max_attempts": 2, "base_delay": 1.0, "seed": 7},
        "failure_policy": "skip",
    },
}


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(solve, inp):
    assert json_equal(solve(inp), solve(inp))


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P036.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


def test_completed_checkpoint_is_idempotent(solve):
    full = solve(RESUME_INPUT)
    resumed = solve(
        {
            "records": RESUME_INPUT["records"],
            "config": {**RESUME_INPUT["config"], "checkpoint": full["checkpoint"]},
        }
    )
    assert json_equal(resumed['output_records'], full['output_records'])
    assert json_equal(resumed['aggregates'], full['aggregates'])
    assert json_equal(resumed['quarantined'], full['quarantined'])
    assert json_equal(resumed['metrics'], full['metrics'])


def test_record_conservation(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        for stage, metrics in out["metrics"]["per_stage"].items():
            assert metrics["quarantined"] <= metrics["failed"]
            assert json_equal(sum((metrics[k] for k in ('succeeded', 'failed', 'dropped', 'deduped', 'superseded'))), metrics['processed'])


def test_metric_totals_attempts_and_progress_accounting(solve, workdir):
    from functional_tests.P036.checks import metric_accounting, progress_accounting
    for inp in ALL_INPUTS:
        out = solve(inp)
        metric_accounting(out, inp, workdir, {})
        progress_accounting(out, inp, workdir, {})


def test_yaml_and_dict_configs_are_equivalent(solve):
    import yaml
    inp = _pipeline([{'value': 1}, {'value': 2}], [{'name': 'keep', 'type': 'filter', 'rule': {'field': 'value', 'op': '>', 'value': 1}}])
    as_dict = solve(inp); as_yaml = solve({**inp, 'config': yaml.safe_dump(inp['config'])})
    for field in ('output_records', 'quarantined', 'metrics', 'aggregates', 'progress'): assert json_equal(as_dict[field], as_yaml[field])
    assert json_equal(as_dict['output_records'], [{'value': 2}]) and json_equal(as_dict['metrics']['per_stage']['keep']['dropped'], 1)


def test_stage_failure_policy_overrides_global_after_retry_exhaustion(solve):
    stage = {'name': 'map', 'type': 'map', 'rules': [], 'failure_policy': 'skip'}
    inp = _pipeline([{'value': 1}, {'value': 2}], [stage], transient_failures=[{'record_index': 0, 'stage': 'map', 'failures_before_success': 2}])
    inp['config']['retry']['max_attempts'] = 2; inp['config']['failure_policy'] = 'abort'
    out = solve(inp)
    assert json_equal(out['output_records'], [{'value': 2}]) and json_equal(out['quarantined'][0]['record_index'], 0)
    assert json_equal(out['metrics']['per_stage']['map']['attempts'], 3)
    inp['config']['stages'][0]['failure_policy'] = 'abort'; inp['config']['failure_policy'] = 'skip'
    with pytest.raises(ValueError, match='map'): solve(inp)


def test_aggregate_correctness(solve):
    out = solve(
        {
            "records": [
                {"id": "a", "type": "g", "value": 1},
                {"id": "b", "type": "g", "value": 2},
                {"id": "c", "type": "g", "value": 3},
            ],
            "config": {
                "chunk_size": 10,
                "stages": [
                    {
                        "name": "agg",
                        "type": "aggregate",
                        "group_by": ["type"],
                        "aggregations": [
                            {"field": "value", "func": "sum"},
                            {"field": "value", "func": "avg"},
                            {"field": "value", "func": "min"},
                            {"field": "value", "func": "max"},
                            {"field": "value", "func": "count"},
                        ],
                    }
                ],
                "retry": {"max_attempts": 1, "base_delay": 1.0, "seed": 1},
                "failure_policy": "skip",
            },
        }
    )
    assert json_equal(out['aggregates'][json.dumps('g')], {'sum_value': 6, 'avg_value': 2.0, 'min_value': 1, 'max_value': 3, 'count_value': 3})


def test_deterministic_output_ordering(solve):
    records = [{"id": f"r{i}", "value": (i * 7) % 5} for i in range(30)]
    out = solve(
        {
            "records": records,
            "config": {
                "chunk_size": 7,
                "stages": [
                    {"name": "bump", "type": "map", "rules": [{"field": "value", "op": "add", "amount": 1}]}
                ],
                "retry": {"max_attempts": 1, "base_delay": 1.0, "seed": 1},
                "failure_policy": "skip",
            },
        }
    )
    ids = [r["id"] for r in out["output_records"]]
    assert json_equal(ids, [r['id'] for r in records])


def _pipeline(records, stages, **controls):
    return {'records': records, 'config': {'stages': stages, 'chunk_size': 1, 'retry': {'max_attempts': 1, 'base_delay': 0, 'seed': 3}, 'failure_policy': 'skip'}, **controls}


def _continue(solve, inp, out, **controls):
    return solve({**inp, **controls, 'config': {**inp['config'], 'checkpoint': out['checkpoint']}})


def test_real_partial_checkpoint_continuation(solve):
    inp = _pipeline([{'id': 'a', 'value': 1}, {'id': 'b', 'value': 2}, {'id': 'c', 'value': 3}], [{'name': 'map', 'type': 'map', 'rules': [{'field': 'value', 'op': 'add', 'amount': 1}]}], max_chunks=1)
    first = solve(inp)
    assert json_equal(first['output_records'], [{'id': 'a', 'value': 2}])
    assert_matches(first['progress'], {'completed_chunks': 1, 'total_chunks': 3, 'all_records_attempted': False, 'quarantined_records': 0, 'complete': False})
    second = _continue(solve, inp, first, max_chunks=1)
    assert json_equal(second['output_records'], [{'id': 'a', 'value': 2}, {'id': 'b', 'value': 3}])
    final = _continue(solve, inp, second, max_chunks=1)
    uninterrupted = solve({**inp, 'max_chunks': None})
    for field in ('output_records', 'quarantined', 'metrics', 'aggregates'): assert json_equal(final[field], uninterrupted[field])
    from functional_tests.P036.checks import progress_projection
    assert json_equal(progress_projection(final['progress']), progress_projection(uninterrupted['progress']))
    assert json_equal(final['metrics']['per_stage']['map']['attempts'], 3)


@pytest.mark.parametrize('requirement', ['FR-04', 'FR-06'], ids=lambda value: value)
def test_quarantine_attempt_cursor_precedes_unseen_chunks(solve, requirement):
    inp = _pipeline([{'value': 1}, {'value': 2}], [{'name': 'map', 'type': 'map', 'rules': [{'field': 'value', 'op': 'add', 'amount': 1}]}], max_chunks=1, transient_failures=[{'record_index': 0, 'stage': 'map', 'failures_before_success': 1}])
    first = solve(inp); second = _continue(solve, inp, first, max_chunks=1); final = _continue(solve, inp, second, max_chunks=1)
    if requirement is None or requirement == 'FR-04':
        assert json_equal(first['output_records'], []) and json_equal(first['quarantined'][0]['record_index'], 0)
        assert first['quarantined'][0]['error'].strip()
        assert json_equal(second['output_records'], [{'value': 2}]) and json_equal(second['quarantined'], [])
        assert json_equal(final['output_records'], [{'value': 2}, {'value': 3}])
    if requirement is None or requirement == 'FR-06':
        assert json_equal(second['metrics']['per_stage']['map']['attempts'], 2)
        assert json_equal(second['metrics']['per_stage']['map']['retried'], 1)
        assert json_equal(final['metrics']['per_stage']['map']['attempts'], 3)
        assert json_equal(final['metrics']['per_stage']['map']['retried'], 1)


@pytest.mark.parametrize('requirement', ['FR-07', 'FR-09', 'FR-10'], ids=lambda value: value)
def test_aggregate_revision_replaces_downstream_results(solve, requirement):
    stages = [{'name': 'up', 'type': 'map', 'rules': []},
              {'name': 'group', 'type': 'aggregate', 'group_by': ['type'], 'aggregations': [{'func': 'sum', 'field': 'value'}]},
              {'name': 'down', 'type': 'map', 'rules': [{'field': 'sum_value', 'op': 'add', 'amount': 10}]}]
    inp = _pipeline([{'type': 'g', 'value': 1}, {'type': 'g', 'value': 2}], stages, transient_failures=[{'record_index': 0, 'stage': 'up', 'failures_before_success': 1}])
    first = solve(inp); final = _continue(solve, inp, first)
    if requirement is None or requirement == 'FR-07':
        assert json_equal(first['aggregates'], {'"g"': {'sum_value': 2}})
        assert json_equal(final['aggregates'], {'"g"': {'sum_value': 3}}) and json_equal(final['quarantined'], [])
        assert json_equal(final['metrics']['per_stage']['up']['attempts'], 3)
    if requirement is None or requirement == 'FR-09':
        down = final['metrics']['per_stage']['down']
        assert json_chain(down['processed'], down['attempts'], 2)
        assert json_chain(down['superseded'], down['succeeded'], 1) and json_equal(down['retried'], 0)
        assert json_equal(final['metrics']['per_stage']['group']['aggregates_computed'], 2)
    if requirement is None or requirement == 'FR-10':
        assert json_equal(first['output_records'], [{'type': 'g', 'sum_value': 12}])
        assert json_equal(final['output_records'], [{'type': 'g', 'sum_value': 13}])


@pytest.mark.parametrize('requirement', ['FR-07', 'FR-09'], ids=lambda value: value)
def test_derived_quarantine_removed_when_group_is_revised(solve, requirement):
    stages = [{'name': 'up', 'type': 'map', 'rules': []}, {'name': 'group', 'type': 'aggregate', 'group_by': ['type'], 'aggregations': [{'func': 'sum', 'field': 'value'}]}, {'name': 'bad', 'type': 'map', 'rules': [{'field': 'missing', 'op': 'add', 'amount': 1}]}]
    inp = _pipeline([{'type': 'g', 'value': 1}, {'type': 'g', 'value': 2}], stages, transient_failures=[{'record_index': 0, 'stage': 'up', 'failures_before_success': 1}])
    first = solve(inp); final = _continue(solve, inp, first)
    if requirement is None or requirement == 'FR-07':
        derived = next(q for q in first['quarantined'] if q['record_index'] is None)
        assert json_equal(derived['derived_identity'], {'aggregate_stage': 'group', 'group_values': ['g'], 'revision': 1})
        assert json_equal(len(final['quarantined']), 1)
        assert json_equal(final['quarantined'][0]['derived_identity'], {'aggregate_stage': 'group', 'group_values': ['g'], 'revision': 2})
        assert not final['progress']['complete']
    if requirement is None or requirement == 'FR-09':
        metrics = final['metrics']['per_stage']['bad']
        assert json_equal(metrics['superseded'], 1) and json_chain(metrics['failed'], metrics['quarantined'], 1)
        assert json_chain(metrics['processed'], metrics['attempts'], 2)
        assert metrics['retried'] == 0


@pytest.mark.parametrize('requirement', ['FR-07', 'FR-08'], ids=lambda value: value)
def test_earlier_recovered_dedup_winner_replaces_later(solve, requirement):
    stages = [{'name': 'up', 'type': 'map', 'rules': []}, {'name': 'dedup', 'type': 'dedup', 'key_field': 'id'}, {'name': 'down', 'type': 'map', 'rules': [{'field': 'value', 'op': 'add', 'amount': 10}]}]
    inp = _pipeline([{'id': 'x', 'value': 1}, {'id': 'x', 'value': 2}], stages, transient_failures=[{'record_index': 0, 'stage': 'up', 'failures_before_success': 1}])
    first = solve(inp); final = _continue(solve, inp, first); again = _continue(solve, inp, final)
    if requirement is None or requirement == 'FR-08':
        assert json_equal(first['output_records'], [{'id': 'x', 'value': 12}])
        assert json_equal(final['output_records'], [{'id': 'x', 'value': 11}])
    if requirement is None or requirement == 'FR-07':
        assert json_equal(final['metrics']['per_stage']['down']['superseded'], 1)
        assert json_equal(again['metrics'], final['metrics']) and json_equal(again['output_records'], final['output_records'])


def test_stage_retry_inherits_global_fields_and_abort_after_retry(solve):
    inp = _pipeline([{'value': 1}], [{'name': 'map', 'type': 'map', 'rules': [], 'retry': {'base_delay': 0}}], transient_failures=[{'record_index': 0, 'stage': 'map', 'failures_before_success': 1}])
    inp['config']['retry']['max_attempts'] = 2; inp['config']['failure_policy'] = 'abort'
    out = solve(inp); assert json_equal(out['output_records'], [{'value': 1}])
    assert json_equal(out['metrics']['per_stage']['map']['attempts'], 2)
    inp['config']['stages'][0]['retry']['max_attempts'] = 1
    with pytest.raises(ValueError, match='map'): solve(inp)


def test_map_attempt_is_atomic_and_runtime_missing_fields_are_isolated(solve):
    inp = _pipeline([{'value': 1}, {'value': 2, 'name': ' ada '}], [{'name': 'map', 'type': 'map', 'rules': [{'field': 'value', 'op': 'add', 'amount': 5}, {'field': 'name', 'op': 'strip'}, {'field': 'name', 'op': 'upper'}]}])
    out = solve(inp); assert json_equal(out['output_records'], [{'value': 7, 'name': 'ADA'}])
    assert json_equal(out['quarantined'][0]['record_index'], 0) and out['quarantined'][0]['derived_identity'] is None
    # Failed attempts cannot mutate the caller's first record; the proxy checks this too.
    assert json_equal(inp['records'][0], {'value': 1})


def test_content_dedup_includes_id_and_numeric_equality(solve):
    inp = _pipeline([{'id': 'x', 'value': 1}, {'id': 'y', 'value': 1}, {'value': 1.0, 'id': 'x'}], [{'name': 'dedup', 'type': 'dedup', 'content_digest': True}])
    out = solve(inp); assert json_equal(out['output_records'], [{'id': 'x', 'value': 1}, {'id': 'y', 'value': 1}])
    assert json_equal(out['metrics']['per_stage']['dedup']['deduped'], 1)


def test_empty_global_and_canonical_numeric_group_outputs(solve):
    aggregations = [{'func': 'sum', 'field': 'value'}, {'func': 'count'}, {'func': 'avg', 'field': 'value'}]
    empty = solve(_pipeline([], [{'name': 'group', 'type': 'aggregate', 'aggregations': aggregations}]))
    assert json_equal(empty['output_records'], [{'sum_value': 0, 'count': 0, 'avg_value': None}])
    assert json_equal(empty['aggregates'], {'[]': {'sum_value': 0, 'count': 0, 'avg_value': None}}) and json_equal(empty['progress']['total_chunks'], 0)
    out = solve(_pipeline([{'kind': 1.0, 'value': 2}, {'kind': 1, 'value': 3}], [{'name': 'group', 'type': 'aggregate', 'group_by': ['kind'], 'aggregations': aggregations}]))
    assert json_equal(out['output_records'], [{'kind': 1, 'sum_value': 5, 'count': 2, 'avg_value': 2.5}])
    assert type(out['output_records'][0]['kind']) is int and json_equal(set(out['aggregates']), {'1'})


@pytest.mark.parametrize('change', ['records', 'config', 'transient'])
def test_checkpoint_identity_is_validated(solve, change):
    inp = _pipeline([{'value': 1}], [{'name': 'map', 'type': 'map', 'rules': []}]); first = solve(inp)
    import copy
    altered = copy.deepcopy(inp)
    if change == 'records': altered['records'][0]['value'] = 2
    elif change == 'config': altered['config']['chunk_size'] = 2
    else: altered['transient_failures'] = [{'record_index': 0, 'stage': 'map', 'failures_before_success': 1}]
    with pytest.raises(ValueError): _continue(solve, altered, first)


@pytest.mark.parametrize('stage', [
    {'name': 'x', 'type': 'filter', 'rule': {'field': 'value', 'op': 'contains', 'value': 'x'}},
    {'name': 'x', 'type': 'map', 'rules': [], 'unknown': True},
    {'name': 'x', 'type': 'dedup', 'key_field': 'id', 'content_digest': True},
    {'name': 'x', 'type': 'aggregate', 'group_by': ['value'], 'aggregations': [{'func': 'count', 'field': 'value'}, {'func': 'count', 'field': 'value'}]},
])
def test_closed_stage_grammar_validation(solve, stage):
    with pytest.raises(ValueError, match='x'): solve(_pipeline([], [stage]))
