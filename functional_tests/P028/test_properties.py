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


def _large_input(intervals=20000, queries=1000):
    ds = []
    for i in range(intervals):
        hour = i % 24
        minute = (i // 24) % 60
        ds.append(
            {
                "id": f"i{i}",
                "series": f"s{i % 50}",
                "start": f"2026-08-01T{hour:02d}:{minute:02d}:00",
                "end": f"2026-08-02T{hour:02d}:{minute:02d}:00",
                "value": i,
            }
        )
    return {
        "dataset": ds,
        "options": {"merge_overlaps": False, "default_value": None},
        "queries": [
            {"id": f"q{i}", "type": "point", "series": f"s{i % 50}", "at": "2026-08-01T12:00:00"}
            for i in range(queries)
        ],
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
    from functional_tests.P028.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", [c for c in ERROR_CASES if not c["input"].get("queries")], ids=[c["name"] for c in ERROR_CASES if not c["input"].get("queries")])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


def test_naive_vs_aware_equivalence(solve):
    naive = {
        "dataset": [
            {"id": "a", "series": "s", "start": "2026-08-01T10:00:00", "end": "2026-08-01T11:00:00", "value": 1}
        ],
        "options": {},
        "queries": [{"id": "q", "type": "coverage", "series": "s", "start": "2026-08-01T10:00:00", "end": "2026-08-01T11:00:00"}],
    }
    aware = {
        "dataset": [
            {"id": "a", "series": "s", "start": "2026-08-01T10:00:00Z", "end": "2026-08-01T11:00:00Z", "value": 1}
        ],
        "options": {},
        "queries": [{"id": "q", "type": "coverage", "series": "s", "start": "2026-08-01T10:00:00Z", "end": "2026-08-01T11:00:00Z"}],
    }
    assert json_chain(solve(naive)['results'][0]['coverage_ratio'], solve(aware)['results'][0]['coverage_ratio'], 1.0)


def test_coverage_never_exceeds_window(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        for r in out["results"]:
            if r["type"] == "coverage" and r['error'] is None:
                assert r["coverage_ratio"] <= 1.0


@pytest.mark.parametrize('requirement', ['FR-06', 'FR-07'], ids=lambda value: value)
def test_gaps_plus_covered_equals_window(solve, requirement):
    out = solve({'dataset': [
        {'id': 'a', 'series': 's', 'start': 0, 'end': 3600000, 'value': 1},
        {'id': 'b', 'series': 's', 'start': 5400000, 'end': 7200000, 'value': 2}],
        'queries': [{'id': 'g', 'type': 'gaps', 'series': 's', 'start': 0, 'end': 7200000},
                    {'id': 'c', 'type': 'coverage', 'series': 's', 'start': 0, 'end': 7200000}]})
    if requirement is None or requirement == 'FR-06':
        assert json_equal(out['results'][1]['covered_duration'], 5400)
        assert json_equal(out['results'][1]['coverage_ratio'], 0.75)
    if requirement is None or requirement == 'FR-07':
        assert_matches(out['results'][0]['gaps'], [{'start': '1970-01-01T01:00:00.000000Z', 'end': '1970-01-01T01:30:00.000000Z', 'duration': 1800}])


def test_point_query_idempotent(solve):
    inp = {
        "dataset": [
            {"id": "i1", "series": "s", "start": "2026-08-01T10:00:00", "end": "2026-08-01T11:00:00", "value": 1}
        ],
        "options": {},
        "queries": [
            {"id": "q", "type": "point", "series": "s", "at": "2026-08-01T10:30:00"},
            {"id": "q", "type": "point", "series": "s", "at": "2026-08-01T10:30:00"},
        ],
    }
    out = solve(inp)
    assert json_equal(out['results'][0], out['results'][1])


def test_merge_overlaps_changes_answers(solve):
    base = {
        "dataset": [
            {"id": "i1", "series": "s", "start": "2026-08-01T10:00:00", "end": "2026-08-01T11:00:00", "value": 1},
            {"id": "i2", "series": "s", "start": "2026-08-01T10:30:00", "end": "2026-08-01T11:30:00", "value": 2},
        ],
        "queries": [{"id": "q", "type": "point", "series": "s", "at": "2026-08-01T10:40:00"}],
    }
    without_merge = solve({**base, "options": {"merge_overlaps": False}})
    with_merge = solve({**base, "options": {"merge_overlaps": True}})
    assert json_equal(len(without_merge['results'][0]['data']), 2)
    assert json_equal(len(with_merge['results'][0]['data']), 1)


@pytest.mark.parametrize('kind', ['point', 'window', 'aggregate', 'coverage', 'gaps'])
def test_fixed_interval_oracle(solve, workdir, kind):
    from functional_tests.P028.checks import interval_answers
    records = [{'id': 'z', 'series': 's', 'start': 0, 'end': 2000, 'value': 4},
               {'id': 'a', 'series': 's', 'start': 0, 'end': 1000, 'value': 2},
               {'id': 'b', 'series': 's', 'start': 3000, 'end': 5000, 'value': 8}]
    query = {'id': 'q', 'type': kind, 'series': 's', 'at': 1000, 'start': 1000, 'end': 6000, 'op': 'avg'}
    if kind == 'point': query = {k: query[k] for k in ('id', 'type', 'series', 'at')}
    elif kind != 'aggregate': query.pop('op'); query.pop('at')
    else: query.pop('at')
    inp = {'dataset': records, 'queries': [query]}
    interval_answers(solve(inp), inp, workdir, {})


def test_touching_merge_earliest_identity_and_value(solve, workdir):
    from functional_tests.P028.checks import merge_answers
    inp = {'dataset': [{'id': 'z', 'series': 's', 'start': 0, 'end': 1000, 'value': 9},
                       {'id': 'a', 'series': 's', 'start': 0, 'end': 500, 'value': 2},
                       {'id': 'b', 'series': 's', 'start': 1000, 'end': 3000, 'value': 5}],
           'options': {'merge_overlaps': True}, 'queries': [
               {'id': 'p', 'type': 'point', 'series': 's', 'at': 2000},
               {'id': 'a', 'type': 'aggregate', 'series': 's', 'start': 0, 'end': 3000, 'op': 'sum'}]}
    out = solve(inp); merge_answers(out, inp, workdir, {})
    assert json_equal(out['results'][0]['data'][0]['id'], 'a') and json_equal(out['results'][1]['value'], 2)


def test_mixed_invalid_queries_do_not_abort_valid_neighbors(solve, workdir):
    from functional_tests.P028.checks import query_isolation
    inp = {'dataset': [], 'queries': [
        {'id': 'same', 'type': 'point', 'series': 's', 'at': 0},
        {'id': 'badtype', 'type': 'unsupported', 'series': 's'},
        None, {'id': 'badtime', 'type': 'point', 'series': 's', 'at': True},
        {'id': 'same', 'type': 'aggregate', 'series': 's', 'start': 0, 'end': 1000, 'op': 'count'}]}
    out = solve(inp); query_isolation(out, inp, workdir, {})
    assert json_equal(out['results'][-1]['value'], 0) and json_equal(out['results'][-1]['count'], 0)


def test_offset_epoch_and_naive_forms_have_identical_canonical_answers(solve):
    variants = [0, '1970-01-01T00:00:00', '1970-01-01T01:00:00+01:00']
    outputs = [solve({'dataset': [{'id': 'a', 'series': 's', 'start': start, 'end': 1000, 'value': 1}],
                      'queries': [{'id': 'q', 'type': 'point', 'series': 's', 'at': 0}]}) for start in variants]
    assert json_chain(outputs[0], outputs[1], outputs[2])
    assert json_equal(outputs[0]['results'][0]['data'][0]['start'], '1970-01-01T00:00:00.000000Z')


def test_coverage_ratio_exact_six_decimal_half_even_ties(solve, workdir):
    from functional_tests.P028.checks import coverage_answers
    inp = {'dataset': [
        {'id': 'a', 'series': 'even', 'start': 0, 'end': '1970-01-01T00:00:00.000001Z', 'value': 1},
        {'id': 'b', 'series': 'odd', 'start': 0, 'end': '1970-01-01T00:00:00.000003Z', 'value': 1}],
        'queries': [{'id': series, 'type': 'coverage', 'series': series, 'start': 0, 'end': 2000} for series in ('even', 'odd')]}
    out = solve(inp); coverage_answers(out, inp, workdir, {})
    assert json_equal([r['coverage_ratio'] for r in out['results']], [0, 2e-06])


@pytest.mark.parametrize('invalid', ['duplicate', 'zero_length', 'bool_timestamp', 'nonfinite_value'])
def test_dataset_validation_is_global(solve, invalid):
    record = {'id': 'a', 'series': 's', 'start': 0, 'end': 1000, 'value': 1}
    records = [record]
    if invalid == 'duplicate': records.append(dict(record))
    if invalid == 'zero_length': record['end'] = 0
    if invalid == 'bool_timestamp': record['start'] = True
    if invalid == 'nonfinite_value': record['value'] = float('inf')
    with pytest.raises(ValueError): solve({'dataset': records, 'queries': []})
