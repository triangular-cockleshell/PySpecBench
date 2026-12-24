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


def _large_input(calls=2000):
    contracts = [
        {
            "name": f"c{i % 5}",
            "version": "1.0.0",
            "provider": "p",
            "consumer": "c",
            "endpoints": [
                {
                    "method": "GET",
                    "path": f"/r{i % 5}",
                    "request_schema": None,
                    "response_schema": {
                        "type": "object",
                        "properties": {"id": {"type": "integer"}},
                        "required": ["id"],
                    },
                    "response_matchers": [{"path": "id", "matcher": "type", "value": "integer"}],
                }
            ],
        }
        for i in range(5)
    ]
    call_list = [
        {
            "contract": f"c{i % 5}",
            "endpoint_method": "GET",
            "endpoint_path": f"/r{i % 5}",
            "request": None,
            "response": {"id": i},
            "label": f"call-{i}",
        }
        for i in range(calls)
    ]
    return {
        "contracts": contracts,
        "calls": call_list,
        "options": {"strict": True, "ignore_extra_response_fields": False},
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
    from functional_tests.P039.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


def test_invalid_results_have_violations(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        for r in out["results"]:
            if r["valid"] is False:
                assert len(r["violations"]) >= 1


def test_results_in_input_order(solve):
    inp = _large_input(20)
    first = solve(inp)
    second = solve(inp)
    assert json_equal([r['label'] for r in first['results']], [f'call-{i}' for i in range(20)])
    assert json_equal(first, second)


def test_summary_matches_results(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        passed = sum(1 for r in out["results"] if r["valid"])
        failed = len(out["results"]) - passed
        assert json_equal(out['summary']['passed'], passed)
        assert json_equal(out['summary']['failed'], failed)


def _contract(name="c", **endpoint):
    return {"name": name, "version": "1.0.0", "provider": "p", "consumer": "q",
            "endpoints": [{"method": "POST", "path": "/x", **endpoint}]}


def _call(**extra):
    return {"contract": "c", "endpoint_method": "POST", "endpoint_path": "/x", **extra}


@pytest.mark.parametrize("a,b,ordering", [
    ("1.0.0-alpha.1+007", "1.0.0+release", 0), ("2.0.0", "10.0.0", -1), ("1.3.0", "1.2.99", 1), ("0.0.0", "0.0.0-beta", 0)])
def test_compare_versions_numeric_core_api(compare_versions, a, b, ordering):
    assert json_equal(compare_versions({'a': a, 'b': b})['ordering'], ordering)


@pytest.mark.parametrize("version", ["01.0.0", "1.0", "v1.0.0", "1.0.0-01", "1.0.0-a..b", "1.0.0+", " 1.0.0"])
def test_compare_versions_rejects_invalid_grammar(compare_versions, version):
    with pytest.raises(ValueError): compare_versions({"a": version, "b": "1.0.0"})


@pytest.mark.parametrize('requirement', ['FR-03', 'FR-08', 'FR-10'], ids=lambda value: value)
def test_malformed_calls_are_isolated_in_input_order(solve, requirement):
    calls = [None, [], {}, _call(label=3), _call(contract='missing'), _call(endpoint_method='GET'), _call(label='valid')]
    out = solve({'contracts': [_contract()], 'calls': calls})
    if requirement is None or requirement == 'FR-10':
        assert json_equal(len(out['results']), 7)
        for index in range(4):
            assert out['results'][index]['valid'] is False
            assert json_equal(len(out['results'][index]['violations']), 1) and json_equal(out['results'][index]['violations'][0]['kind'], 'call_structure')
        assert out['results'][0]['label'] is None and out['results'][0]['contract'] is None
    if requirement is None or requirement == 'FR-08':
        assert out['results'][4]['valid'] is False
        assert json_equal([v['kind'] for v in out['results'][4]['violations']], ['unknown_contract'])
    if requirement is None or requirement == 'FR-03':
        assert json_equal([v['kind'] for v in out['results'][5]['violations']], ['unknown_endpoint'])
        assert out['results'][6]['valid'] is True and json_equal(out['results'][6]['label'], 'valid')


@pytest.mark.parametrize('requirement', ['FR-04', 'FR-05', 'FR-07'], ids=lambda value: value)
def test_request_response_full_schema_constraints_remain_authoritative(solve, requirement):
    schema = {'type': 'object', 'properties': {'id': {'type': 'integer'}}, 'required': ['id'], 'additionalProperties': False}
    inp = {'contracts': [_contract(request_schema=schema, response_schema=schema)],
           'calls': [_call(request={}, response={'id': True, 'extra': 1})],
           'options': {'strict': False, 'ignore_extra_response_fields': True}}
    out = solve(inp); violations = out['results'][0]['violations']
    if requirement is None or requirement == 'FR-04':
        assert json_equal([(v['kind'], v['path']) for v in violations if v['kind'] == 'request_schema'], [('request_schema', '/id')])
    if requirement is None or requirement == 'FR-05':
        assert json_equal([(v['kind'], v['path']) for v in violations if v['kind'] == 'response_schema'], [('response_schema', '/extra'), ('response_schema', '/id')])
    if requirement is None or requirement == 'FR-07':
        normal = solve({**inp, 'options': {'strict': True, 'ignore_extra_response_fields': False}})
        project = lambda value: [(v['kind'], v['path']) for v in value['results'][0]['violations']]
        assert json_equal(project(out), project(normal))
        assert json_equal([v['kind'] for v in violations], ['request_schema', 'response_schema', 'response_schema'])


SCHEMA_POINTER_VECTORS = [
    ({'type': 'object', 'required': ['name']}, {}, ['/name']),
    ({'type': 'object', 'additionalProperties': False}, {'a/b': 1, '~': 2}, ['/a~1b', '/~0']),
    (False, None, ['']),
    ({'type': 'number'}, [], ['']),
    ({'type': 'array', 'items': {'type': 'integer'}}, [1, 'bad', False], ['/1', '/2']),
    ({'type': 'object', 'properties': {'a/b': {'type': 'object', 'required': ['~key'], 'additionalProperties': False}}},
     {'a/b': {'extra/key': 2}}, ['/a~1b/extra~1key', '/a~1b/~0key']),
]


@pytest.mark.parametrize('schema,response,paths', SCHEMA_POINTER_VECTORS)
def test_response_schema_json_pointer_locations(solve, schema, response, paths):
    inp = {'contracts': [_contract(response_schema=schema)], 'calls': [_call(response=response)],
           'options': {'strict': False, 'ignore_extra_response_fields': True}}
    observed = solve(inp)['results'][0]['violations']
    assert json_equal([(v['kind'], v['path']) for v in observed], [('response_schema', p) for p in paths])
    assert all(type(v['message']) is str and v['message'].strip() for v in observed)


def test_request_schema_missing_escaped_child_pointer(solve):
    schema = {'type': 'object', 'required': ['a/b', '~key']}
    inp = {'contracts': [_contract(request_schema=schema)], 'calls': [_call(request={})]}
    observed = solve(inp)['results'][0]['violations']
    assert json_equal([(v['kind'], v['path']) for v in observed], [('request_schema', '/a~1b'), ('request_schema', '/~0key')])


@pytest.mark.parametrize('schema,response,expected', [
    ({'type': 'object', 'additionalProperties': True}, {'extra': 'x'}, []),
    ({'type': 'object', 'additionalProperties': {'type': 'integer'}}, {'extra': 1}, []),
    ({'type': 'object', 'additionalProperties': {'type': 'integer'}}, {'extra': 'bad'}, [('response_schema', '/extra')]),
    ({'type': 'object', 'additionalProperties': False}, {'extra': 1}, [('response_schema', '/extra')]),
    ({'type': 'object', 'unevaluatedProperties': False}, {'extra': 1}, [('response_schema', '/extra')]),
    ({'allOf': [{'type': 'object', 'properties': {'id': {'type': 'integer'}}, 'additionalProperties': False}]},
     {'id': 1, 'extra': 2}, [('response_schema', '/extra')]),
    ({'$defs': {'body': {'type': 'object', 'additionalProperties': False}}, '$ref': '#/$defs/body'},
     {'extra': 1}, [('response_schema', '/extra')]),
])
def test_explicit_schema_extra_field_policy_avoids_duplicate_framework_errors(solve, schema, response, expected):
    inp = {'contracts': [_contract(response_schema=schema)], 'calls': [_call(response=response)]}
    for ignore in (False, True):
        out = solve({**inp, 'options': {'strict': True, 'ignore_extra_response_fields': ignore}})
        assert json_equal([(v['kind'], v['path']) for v in out['results'][0]['violations']], expected)
        assert out['results'][0]['valid'] is (not expected)


@pytest.mark.parametrize("strict,count", [(True, 4), (False, 1)])
def test_missing_matcher_paths_strict_only_affects_equals_type_regex(solve, strict, count):
    matchers = [{"path": "eq", "matcher": "equals", "value": 1}, {"path": "type", "matcher": "type", "value": "string"},
                {"path": "rx", "matcher": "regex", "value": "x"}, {"path": "required", "matcher": "present"}, {"path": "absent", "matcher": "absent"}]
    out = solve({"contracts": [_contract(response_matchers=matchers)], "calls": [_call(response={})], "options": {"strict": strict}})
    assert json_equal(len(out['results'][0]['violations']), count)
    assert json_equal([v['path'] for v in out['results'][0]['violations']], ['eq', 'type', 'rx', 'required'] if strict else ['required'])


def test_matcher_deep_equality_boolean_distinction_and_regex_search(solve):
    matchers = [{"path": "eq", "matcher": "equals", "value": {"b": [1.0], "a": None}},
                {"path": "flag", "matcher": "equals", "value": 1}, {"path": "flag", "matcher": "type", "value": "integer"},
                {"path": "integer", "matcher": "type", "value": "integer"}, {"path": "text", "matcher": "regex", "value": "é"},
                {"path": "null", "matcher": "present"}, {"path": "null", "matcher": "absent"}]
    response = {"eq": {"a": None, "b": [1]}, "flag": True, "integer": 2.0, "text": "préfixe", "null": None}
    out = solve({"contracts": [_contract(response_matchers=matchers)], "calls": [_call(response=response)]})
    assert json_equal([v['path'] for v in out['results'][0]['violations']], ['flag', 'flag', 'null'])


def test_matcher_numeric_object_keys_and_canonical_array_indices(solve):
    matchers = [{"path": "object.01", "matcher": "equals", "value": 7}, {"path": "array.0", "matcher": "equals", "value": 3},
                {"path": "array.01", "matcher": "present"}, {"path": "array.-1", "matcher": "absent"}]
    out = solve({"contracts": [_contract(response_matchers=matchers)], "calls": [_call(response={"object": {"01": 7}, "array": [3, 7]})]})
    assert json_equal([v['path'] for v in out['results'][0]['violations']], ['array.01'])


def test_framework_extra_fields_are_top_level_and_option_controlled(solve):
    inp = {"contracts": [_contract(response_matchers=[{"path": "user.id", "matcher": "present"}])],
           "calls": [_call(response={"user": {"id": 1, "nested": 2}, "extra": 3})]}
    out = solve(inp)
    assert json_equal(len(out['results'][0]['violations']), 1) and json_equal(out['results'][0]['violations'][0]['path'], 'extra')
    assert solve({**inp, "options": {"ignore_extra_response_fields": True}})["results"][0]["valid"] is True


@pytest.mark.parametrize('requirement', ['FR-05', 'FR-10'], ids=lambda value: value)
def test_local_schema_refs_primitives_and_default_null_bodies(solve, requirement):
    schema = {'$defs': {'item': {'type': 'integer', 'minimum': 1}}, 'type': 'array', 'items': {'$ref': '#/$defs/item'}, 'minItems': 1}
    inp = {'contracts': [_contract(request_schema={'type': 'null'}, response_schema=schema)],
           'calls': [_call(response=[1, 2]), _call(response=[0]), _call(response=None)]}
    out = solve(inp)
    if requirement is None or requirement == 'FR-05':
        assert json_equal([r['valid'] for r in out['results']], [True, False, False])
        assert all((json_equal(v['kind'], 'response_schema') for r in out['results'][1:] for v in r['violations']))
    if requirement is None or requirement == 'FR-10':
        explicit = solve({**inp, 'calls': [_call(request=None, response=[1, 2])]})
        assert out['results'][0]['valid'] is True and explicit['results'][0]['valid'] is True
        omitted = solve({'contracts': [_contract(request_schema={'type': 'null'}, response_schema={'type': 'null'})], 'calls': [_call()]})
        assert omitted['results'][0]['valid'] is True


def test_summary_covers_zero_call_contracts_and_excludes_unknown_names(solve):
    out = solve({"contracts": [_contract("z"), _contract("c")], "calls": [_call(), _call(contract="unknown")]})
    assert_matches(out['summary']['by_contract'], [{'name': 'c', 'calls_checked': 1, 'passed': 1, 'failed': 0, 'valid': True}, {'name': 'z', 'calls_checked': 0, 'passed': 0, 'failed': 0, 'valid': True}])
    assert json_equal(out['summary']['calls_checked'], 2) and json_equal(out['summary']['failed'], 1)
    assert json_equal([r['name'] for r in out['contract_validation']], ['z', 'c'])
    assert all((r['valid'] and json_equal(r['errors'], []) for r in out['contract_validation']))


@pytest.mark.parametrize("schema", [{"$ref": "https://example.invalid/schema"}, {"$ref": "#/$defs/missing"}, {"$schema": "http://json-schema.org/draft-07/schema#"}, {"type": "nonsense"}])
def test_invalid_schema_declarations_fail_before_calls(solve, schema):
    with pytest.raises(ValueError): solve({"contracts": [_contract(response_schema=schema)], "calls": []})


def test_meta_schema_duplicate_and_metadata_rules(solve):
    contract = {**_contract(), "custom_metadata": {"ignored": 1}}
    assert solve({"contracts": [contract], "calls": []})["contract_validation"][0]["valid"]
    with pytest.raises(ValueError): solve({"contracts": [contract, contract], "calls": []})
    with pytest.raises(ValueError): solve({"contracts": [{**contract, "endpoints": contract["endpoints"] * 2}], "calls": []})
