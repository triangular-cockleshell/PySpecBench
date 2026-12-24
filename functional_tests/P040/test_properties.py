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

ROUND_TRIP_INPUT = {
    "documents": [{"version": 1, "data": {"a": 5, "keep": "k"}}],
    "schema_versions": [
        {"version": 1, "schema": {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}},
        {"version": 2, "schema": {"type": "object", "properties": {"b": {"type": "integer"}}, "required": ["b"]}},
    ],
    "migrations": [
        {"from": 1, "to": 2, "ops": [{"op": "rename_field", "field": "a", "to": "b"}]},
    ],
    "target_version": 2,
    "policy": {"unknown_fields": "preserve"},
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
    from functional_tests.P040.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


def test_forward_backward_round_trip(solve):
    forward = solve(ROUND_TRIP_INPUT)
    assert json_equal(forward['documents'][0]['data'], {'b': 5, 'keep': 'k'})
    backward = solve({**ROUND_TRIP_INPUT, "documents": forward["documents"], "target_version": 1})
    assert json_equal(backward['documents'][0]['data'], {'a': 5, 'keep': 'k'})


def test_identity_byte_identical(solve):
    inp = {
        "documents": [{"version": 1, "data": {"a": [1, {"x": None}], "b": "z"}}],
        "schema_versions": [{"version": 1, "schema": {"type": "object"}}],
        "migrations": [],
        "target_version": 1,
        "policy": {"unknown_fields": "preserve"},
    }
    out = solve(inp)
    assert json_equal(out['documents'][0], inp['documents'][0])
    assert json_equal(out['report'][0]['status'], 'unchanged')


def test_atomicity_failed_docs_never_partial(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        for i, r in enumerate(out["report"]):
            if r["status"] == "failed":
                assert json_equal(out['documents'][i]['version'], inp['documents'][i]['version'])
                assert json_equal(out['documents'][i]['data'], inp['documents'][i]['data'])


def test_every_document_reported_once(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        assert json_equal(len(out['report']), len(inp['documents']))


def _registry(documents, migrations, target=3, policy="preserve", schemas=None):
    return {"documents": documents, "schema_versions": schemas or [{"version": n, "schema": {"type": "object"}} for n in (1, 2, 3)],
            "migrations": migrations, "target_version": target, "policy": {"unknown_fields": policy}}


@pytest.mark.parametrize('requirement', ['FR-04', 'FR-05', 'FR-06', 'FR-09'], ids=lambda value: value)
def test_two_hop_lossless_reverse_uses_actual_forward_documents(solve, requirement):
    docs = [{'version': 1, 'data': {'profile': {'first': 'Ada'}, 'box': {}, 'keep': [None, 2]}}]
    edges = [{'from': 1, 'to': 2, 'ops': [{'op': 'rename_field', 'field': 'profile.first', 'to': 'name'}]},
             {'from': 2, 'to': 3, 'ops': [{'op': 'move_field', 'from': 'profile.name', 'to': 'box.full'}]}]
    forward = solve(_registry(docs, edges)); reverse = solve(_registry(forward['documents'], edges, target=1))
    if requirement is None or requirement == 'FR-04':
        assert json_equal(forward['documents'], [{'version': 3, 'data': {'profile': {}, 'box': {'full': 'Ada'}, 'keep': [None, 2]}}])
    if requirement is None or requirement == 'FR-05':
        assert json_equal(forward['report'][0]['steps'], ['1->2', '2->3'])
        assert json_equal(reverse['report'][0]['steps'], ['3->2', '2->1'])
    if requirement is None or requirement == 'FR-06':
        assert json_equal(reverse['documents'], docs)
    if requirement is None or requirement == 'FR-09':
        for output in (forward, reverse):
            assert json_equal(len(output['report']), 1) and json_equal(output['report'][0]['index'], 0)
            assert json_equal(output['report'][0]['status'], 'migrated') and output['report'][0]['reason'] is None


def test_reverse_multiple_invertible_paths_are_ambiguous(solve):
    edges = [{'from': 1, 'to': 2, 'ops': []}, {'from': 2, 'to': 3, 'ops': []}, {'from': 1, 'to': 3, 'ops': []}]
    doc = {'version': 3, 'data': {'keep': 1}}
    out = solve(_registry([doc], edges, target=1))
    assert json_equal(out['documents'], [doc]) and json_equal(out['report'][0]['reason'], 'ambiguous_chain') and json_equal(out['report'][0]['steps'], [])


def test_ordered_strip_upper_transform_operations(solve):
    edges = [{'from': 1, 'to': 3, 'ops': [{'op': 'transform_value', 'field': 'name', 'expression': 'strip'},
                                        {'op': 'transform_value', 'field': 'name', 'expression': 'upper'}]}]
    out = solve(_registry([{'version': 1, 'data': {'name': ' ada '}}], edges))
    assert json_equal(out['documents'], [{'version': 3, 'data': {'name': 'ADA'}}])


@pytest.mark.parametrize('failure,edges,start,requirement', [
    pytest.param(failure, edges, start, requirement, id=f'{failure}-{requirement}')
    for failure, edges, start in [
        ('no_chain', [], 1),
        ('ambiguous_chain', [{'from': 1, 'to': 3, 'ops': []}, {'from': 1, 'to': 2, 'ops': []}, {'from': 2, 'to': 3, 'ops': []}], 1),
        ('non_invertible_chain', [{'from': 1, 'to': 3, 'ops': [{'op': 'add_default', 'field': 'x', 'value': 1}]}], 3),
        ('unknown_schema', [], 99)]
    for requirement in (['FR-05', 'FR-08', 'FR-09'] if failure in ('no_chain', 'ambiguous_chain') else
                        ['FR-06', 'FR-08', 'FR-09'] if failure == 'non_invertible_chain' else ['FR-08', 'FR-09'])])
def test_chain_failure_is_per_document(solve, failure, edges, start, requirement):
    target = 1 if failure == 'non_invertible_chain' else 3
    docs = [{'version': start, 'data': {'x': 1}}, {'version': target, 'data': {'ok': True}}]
    out = solve(_registry(docs, edges, target=target))
    if requirement in ('FR-05', 'FR-06'):
        assert json_equal(out['report'][0]['reason'], failure)
    if requirement == 'FR-08':
        assert json_equal(out['documents'][0], docs[0]) and json_equal(out['documents'][1], docs[1])
        assert json_equal(out['report'][0]['status'], 'failed') and json_equal(out['report'][1]['status'], 'unchanged')
    if requirement == 'FR-09':
        assert_matches(out['report'], [{'index': 0, 'status': 'failed', 'steps': [], 'reason': failure},
                                      {'index': 1, 'status': 'unchanged', 'steps': [], 'reason': None}])


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-08'], ids=lambda value: value)
def test_second_hop_schema_failure_rolls_back_original(solve, requirement):
    schemas = [{'version': 1, 'schema': {'type': 'object'}}, {'version': 2, 'schema': {'type': 'object'}},
               {'version': 3, 'schema': {'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name']}}]
    edges = [{'from': 1, 'to': 2, 'ops': [{'op': 'rename_field', 'field': 'old', 'to': 'name'}]}, {'from': 2, 'to': 3, 'ops': []}]
    docs = [{'version': 1, 'data': {'old': 4}}, {'version': 1, 'data': {'old': 'Ada'}}]; out = solve(_registry(docs, edges, schemas=schemas))
    if requirement is None or requirement == 'FR-02':
        assert json_equal(out['report'][0]['reason'], 'schema_validation')
        assert json_equal(out['documents'][1], {'version': 3, 'data': {'name': 'Ada'}})
    if requirement is None or requirement == 'FR-08':
        assert json_equal(out['documents'][0], docs[0])
        assert json_equal(out['report'][0]['status'], 'failed') and json_equal(out['report'][0]['steps'], [])
        assert json_equal(out['report'][1]['status'], 'migrated')


def test_array_ops_remove_then_insert_and_preserve_present_null(solve):
    ops = [{"op": "move_field", "from": "items.0", "to": "items.2"},
           {"op": "add_default", "field": "items.1", "value": "replace"},
           {"op": "add_default", "field": "items.3", "value": "appended"},
           {"op": "remove_field", "field": "items.0"}, {"op": "remove_field", "field": "missing"}]
    out = solve(_registry([{"version": 1, "data": {"items": ["a", "b", None]}}], [{"from": 1, "to": 3, "ops": ops}]))
    assert json_equal(out['documents'], [{'version': 3, 'data': {'items': [None, 'a', 'appended']}}])


@pytest.mark.parametrize('requirement', ['FR-04', 'FR-08'], ids=lambda value: value)
@pytest.mark.parametrize('op', [
    {'op': 'rename_field', 'field': 'items.0', 'to': 'x'}, {'op': 'move_field', 'from': 'x', 'to': 'x.child'},
    {'op': 'add_default', 'field': 'absent.child', 'value': 1}, {'op': 'remove_field', 'field': 'items.9'},
    {'op': 'transform_value', 'field': 'x', 'expression': 'upper'}])
def test_runtime_path_errors_are_isolated_and_atomic(solve, op, requirement):
    original = {'version': 1, 'data': {'items': ['a'], 'x': 1}}
    out = solve(_registry([original, {'version': 3, 'data': {}}], [{'from': 1, 'to': 3, 'ops': [op]}]))
    if requirement is None or requirement == 'FR-04':
        assert json_equal(out['report'][0]['reason'], 'path_error')
    if requirement is None or requirement == 'FR-08':
        assert json_equal(out['documents'][0], original) and json_equal(out['report'][0]['steps'], [])
        assert json_equal(out['report'][0]['status'], 'failed') and json_equal(out['report'][1]['status'], 'unchanged')


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-07', 'FR-09'], ids=lambda value: value)
def test_unknown_field_policy_runs_initially_and_at_every_hop(solve, requirement):
    schemas = [{'version': 1, 'schema': {'type': 'object', 'properties': {'a': {'type': 'integer'}}}},
               {'version': 2, 'schema': {'type': 'object', 'properties': {'b': {'type': 'integer'}}}},
               {'version': 3, 'schema': {'type': 'object', 'properties': {'c': {'type': 'integer'}}}}]
    edges = [{'from': 1, 'to': 2, 'ops': [{'op': 'rename_field', 'field': 'a', 'to': 'b'}, {'op': 'add_default', 'field': 'hop_extra', 'value': 1}]},
             {'from': 2, 'to': 3, 'ops': [{'op': 'rename_field', 'field': 'b', 'to': 'c'}]}]
    if requirement is None or requirement == 'FR-02':
        out = solve(_registry([{'version': 1, 'data': {'a': 4, 'initial_extra': 7}}], edges, policy='drop', schemas=schemas))
        assert json_equal(out['documents'], [{'version': 3, 'data': {'c': 4}}])
    identity = solve(_registry([{'version': 3, 'data': {'c': 4, 'extra': 7}}], edges, policy='drop', schemas=schemas))
    if requirement is None or requirement == 'FR-07':
        assert json_equal(identity['documents'][0]['data'], {'c': 4})
        error = solve(_registry([{'version': 1, 'data': {'a': 4, 'extra': 7}}], edges, policy='error', schemas=schemas))
        assert json_equal(error['report'][0]['reason'], 'unknown_field')
        kept = solve(_registry([{'version': 3, 'data': {'c': 4, 'extra': 7}}], edges, policy='preserve', schemas=schemas))
        assert json_equal(kept['documents'][0]['data'], {'c': 4, 'extra': 7})
    if requirement is None or requirement == 'FR-09':
        assert_matches(identity['report'], [{'index': 0, 'status': 'unchanged', 'steps': [], 'reason': None}])


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-07'], ids=lambda value: value)
def test_schema_local_refs_composition_and_scalar_documents(solve, requirement):
    schema = {'$defs': {'base': {'properties': {'base': {'type': 'integer'}}}}, 'allOf': [{'$ref': '#/$defs/base'}],
              'if': {'properties': {'kind': {'const': 'a'}}}, 'then': {'properties': {'a': {'type': 'string'}}},
              'else': {'properties': {'b': {'type': 'string'}}}}
    if requirement is None or requirement == 'FR-07':
        out = solve(_registry([{'version': 1, 'data': {'base': 1, 'kind': 'a', 'a': 'yes', 'b': 'also allowed', 'extra': 8}}], [], target=1, policy='drop', schemas=[{'version': 1, 'schema': schema}]))
        assert json_equal(out['documents'][0]['data'], {'base': 1, 'kind': 'a', 'a': 'yes', 'b': 'also allowed'})
    if requirement is None or requirement == 'FR-02':
        primitive = solve(_registry([{'version': 1, 'data': None}, {'version': 1, 'data': [1, 2]}, {'version': 1, 'data': 'x'}], [], target=1, schemas=[{'version': 1, 'schema': {'type': ['null', 'array']}}]))
        assert json_equal([r['status'] for r in primitive['report']], ['unchanged', 'unchanged', 'failed'])
        assert json_equal(primitive['report'][2]['reason'], 'schema_validation')


@pytest.mark.parametrize("edge", [{"from": 1, "to": 1, "ops": []}, {"from": 3, "to": 1, "ops": []}, {"from": True, "to": 3, "ops": []}], ids=["equal", "decreasing", "bool"])
def test_declared_reverse_equal_or_bool_versions_are_registry_errors(solve, edge):
    with pytest.raises(ValueError): solve(_registry([], [edge]))


@pytest.mark.parametrize("bad", [
    {"op": "rename_field", "field": "x", "to": "nested.y"},
    {"op": "transform_value", "field": "x", "expression": "eval(value)"},
    {"op": "move_field", "from": "x..y", "to": "z"},
])
def test_malformed_ops_are_global_even_without_documents(solve, bad):
    with pytest.raises(ValueError): solve(_registry([], [{"from": 1, "to": 3, "ops": [bad]}]))


@pytest.mark.parametrize('schema', [
    {'$schema': 'http://json-schema.org/draft-07/schema#'}, {'$ref':'https://example.invalid/schema'},
    {'$ref':'#/$defs/missing'}, {'type':'nonsense'},
])
def test_invalid_draft_or_reference_is_global_registry_error(solve, schema):
    with pytest.raises(ValueError): solve(_registry([], [], target=1, schemas=[{'version':1,'schema':schema}]))


def test_boolean_schemas_are_valid_registry_entries(solve):
    schemas = [{'version':1,'schema':True}, {'version':2,'schema':False}]
    docs = [{'version':1,'data':None}, {'version':2,'data':{'x':1}}]
    permissive = solve(_registry([docs[0]], [], target=1, schemas=schemas))
    assert json_equal(permissive['documents'], [docs[0]]) and json_equal(permissive['report'][0]['status'], 'unchanged')
    rejecting = solve(_registry([docs[1]], [], target=2, schemas=schemas))
    assert json_equal(rejecting['documents'], [docs[1]]) and json_equal(rejecting['report'][0]['reason'], 'schema_validation')


def test_forward_registry_accepts_invertible_edges_without_declared_cycle(solve):
    edges = [{'from':1, 'to':2, 'ops':[{'op':'rename_field','field':'old','to':'new'}]},
             {'from':2, 'to':3, 'ops':[{'op':'move_field','from':'new','to':'box.new'}]}]
    out = solve(_registry([], edges))
    assert out['documents'] == [] and out['report'] == []
