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


def _large_input(events=20000):
    machine = {
        "name": "m",
        "initial": "s0",
        "states": [f"s{i}" for i in range(100)],
        "transitions": [
            {"from": f"s{i}", "event": "next", "to": f"s{(i + 1) % 100}"} for i in range(100)
        ],
    }
    script = [{"event": "next", "context_delta": {"n": i}} for i in range(events)]
    return {"machine": machine, "script": script}


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(solve, inp):
    assert json_equal(solve(inp), solve(inp))


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P031.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


def test_state_chaining_invariant(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        prev = inp["machine"]["initial"]
        for entry in out["history"]:
            assert json_equal(entry['state_before'], prev)
            prev = entry["state_after"]
        assert json_equal(out['final_state'], prev)


def test_transition_reason_invariant(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        for entry in out["history"]:
            if entry["transitioned"]:
                assert json_equal(entry['reason'], 'ok')
            else:
                assert entry["reason"] in ("guard_false", "unhandled_event")


def test_visited_first_visit_order(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        seen = {inp["machine"]["initial"]}
        assert json_equal(out['visited_states'][0], inp['machine']['initial'])
        for state in out["visited_states"][1:]:
            assert state not in seen
            seen.add(state)


def test_unreachable_warning_present(solve):
    inp = {
            "machine": {
                "name": "m",
                "initial": "a",
                "states": ["a", "b", "orphan"],
                "transitions": [{"from": "a", "event": "go", "to": "b"}],
            },
            "script": [],
        }
    out = solve(inp)
    from functional_tests.P031.checks import static_warnings
    static_warnings(out, inp, pathlib.Path('.'), {})


def test_static_warning_content_order_and_guard_independent_reachability(solve):
    inp = {'machine': {'name': 'm', 'initial': 'a', 'states': ['z', 'a', 'r', 'q', 'b'], 'transitions': [
        {'from': 'q', 'event': 'two', 'to': 'r'}, {'from': 'r', 'event': 'one', 'to': 'q'},
        {'from': 'a', 'event': 'blocked', 'to': 'b', 'guard': {'op': 'eq', 'left': 1, 'right': 2}}]}, 'script': []}
    out = solve(inp)
    assert json_equal(out['validation']['warnings'], [
        'unreachable_state:"q"', 'unreachable_state:"r"', 'unreachable_state:"z"',
        'unreachable_transition:["q","two","r"]', 'unreachable_transition:["r","one","q"]'])
    assert json_equal(out['validation']['errors'], [])


@pytest.mark.parametrize('requirement', ['FR-01', 'FR-04', 'FR-06', 'FR-08', 'FR-09'], ids=lambda value: value)
def test_context_delta_overrides_guards_and_records_self_transitions(solve, requirement):
    inp = {'machine': {'name': 'm', 'initial': 'a', 'states': ['a', 'b'], 'transitions': [
        {'from': 'a', 'event': 'go', 'to': 'a', 'guard': {'op': 'eq', 'left': 'context.x', 'right': 2}, 'log': 'self'},
        {'from': 'a', 'event': 'next', 'to': 'b', 'log': 'next'}]}, 'script': [
            {'event': 'go', 'context_delta': {'x': 1}}, {'event': 'go', 'context_delta': {'x': 2}}, {'event': 'next'}]}
    if requirement == 'FR-01':
        accepted = solve({**inp, 'script': []})
        assert json_equal(accepted['validation']['errors'], []) and json_equal(accepted['final_state'], 'a')
        assert json_equal(accepted['history'], [])
        return
    out = solve(inp)
    if requirement is None or requirement == 'FR-04':
        assert json_equal([h['guard_result'] for h in out['history']], [False, True, None])
    if requirement is None or requirement == 'FR-06':
        assert json_equal([h['log'] for h in out['history']], [None, 'self', 'next'])
        assert out['history'][1]['transitioned'] is True and json_chain(out['history'][1]['state_before'], out['history'][1]['state_after'], 'a')
    if requirement is None or requirement == 'FR-08':
        assert out['history'][0]['transitioned'] is False and json_equal(out['history'][0]['reason'], 'guard_false')
        assert json_chain(out['history'][0]['state_before'], out['history'][0]['state_after'], 'a')
    if requirement is None or requirement == 'FR-09':
        assert json_equal([h['event'] for h in out['history']], ['go', 'go', 'next'])
        assert json_equal(out['visited_states'], ['a', 'b']) and json_equal(out['final_state'], 'b')


@pytest.mark.parametrize('requirement', ['FR-05', 'FR-07'], ids=lambda value: value)
def test_missing_guard_key_and_unhandled_event_emit_runtime_warnings(solve, requirement):
    machine = {'name': 'm', 'initial': 'a', 'states': ['a'], 'transitions': [
        {'from': 'a', 'event': 'guard', 'to': 'a', 'guard': {'op': 'eq', 'left': 'context.missing', 'right': 1}}]}
    event = 'guard' if requirement == 'FR-05' else 'unknown'
    inp = {'machine': machine, 'script': [{'event': event}]}
    out = solve(inp)
    if requirement == 'FR-05':
        assert out['history'][0]['guard_result'] is False and json_equal(out['history'][0]['reason'], 'guard_false')
    else:
        assert out['history'][0]['transitioned'] is False and json_equal(out['history'][0]['reason'], 'unhandled_event')
        assert json_equal(out['history'][0]['state_after'], 'a')
    from functional_tests.P031.checks import runtime_warnings
    runtime_warnings(out, inp, pathlib.Path('.'), {})


GUARD_VECTORS = [
    ('eq', 1, 1.0, True), ('eq', True, 1, False), ('eq', {'a': [1]}, {'a': [1.0]}, True),
    ('neq', True, 1, True), ('neq', 'x', 'x', False),
    ('gt', 2, 1, True), ('gt', 1, 1, False), ('gte', 1, 1, True), ('gte', 0, 1, False),
    ('lt', 'a', 'b', True), ('lt', 'b', 'a', False), ('lte', 1, 1.0, True), ('lte', 2, 1, False),
    ('gte', True, 0, False), ('lt', 1, '2', False),
    ('contains', 'Straße', 'raß', True), ('contains', 'abc', 1, False),
    ('contains', [1, {'x': None}], {'x': None}, True), ('contains', [1], True, False),
    ('contains', {'k': None}, 'k', True), ('contains', {'k': 1}, 1, False), ('contains', 3, 3, False),
]


@pytest.mark.parametrize('op,left,right,expected', GUARD_VECTORS)
def test_all_guard_comparisons_and_contains_types(solve, op, left, right, expected):
    guard = {'op': op, 'left': left, 'right': right}
    out = solve({'machine': {'name': 'm', 'initial': 'a', 'states': ['a'], 'transitions': [
        {'from': 'a', 'event': 'go', 'to': 'a', 'guard': guard}]}, 'script': [{'event': 'go'}]})
    assert out['history'][0]['guard_result'] is expected
    assert json_equal(out['warnings'], [])


@pytest.mark.parametrize('op,children,expected', [
    ('and', [True, False], False), ('and', [True, True], True),
    ('or', [False, True], True), ('or', [False, False], False), ('not', [False], True), ('not', [True], False),
])
def test_composite_guard_truth_tables(solve, op, children, expected):
    guard = {'op': op, 'operands': [{'op': 'eq', 'left': value, 'right': True} for value in children]}
    out = solve({'machine': {'name': 'm', 'initial': 'a', 'states': ['a'], 'transitions': [
        {'from': 'a', 'event': 'go', 'to': 'a', 'guard': guard}]}, 'script': [{'event': 'go'}]})
    assert out['history'][0]['guard_result'] is expected and json_equal(out['warnings'], [])


@pytest.mark.parametrize('guard,context', [
    ({'op': 'eq', 'left': 'context.a.b', 'right': 'context.x'}, {'a.b': 7, 'x': 7, 'a': {'b': 99}}),
    ({'op': 'eq', 'left': [{'literal': 'context.not_a_reference'}], 'right': [{'literal': 'context.not_a_reference'}]}, {}),
])
def test_context_references_are_top_level_and_supported_on_both_sides(solve, guard, context):
    out = solve({'machine': {'name': 'm', 'initial': 'a', 'states': ['a'], 'transitions': [
        {'from': 'a', 'event': 'go', 'to': 'a', 'guard': guard}]}, 'script': [{'event': 'go', 'context_delta': context}]})
    assert out['history'][0]['guard_result'] is True and json_equal(out['warnings'], [])


@pytest.mark.parametrize('guard', [
    {'op': 'not', 'operands': [{'op': 'eq', 'left': 'context.absent', 'right': 1}]},
    {'op': 'or', 'operands': [{'op': 'eq', 'left': 1, 'right': 1}, {'op': 'eq', 'left': 'context.absent', 'right': 1}]},
    {'op': 'and', 'operands': [{'op': 'eq', 'left': 1, 'right': 2}, {'op': 'eq', 'left': 'context.absent', 'right': 1}]},
    {'op': 'eq', 'left': 'context.z', 'right': 'context.a'},
    {'op': 'or', 'operands': [{'op': 'eq', 'left': 'context.absent', 'right': 1}] * 2},
])
def test_missing_keys_precede_composite_short_circuit(solve, guard):
    inp = {'machine': {'name': 'm', 'initial': 'a', 'states': ['a'], 'transitions': [
        {'from': 'a', 'event': 'go', 'to': 'a', 'guard': guard}]}, 'script': [{'event': 'go'}]}
    out = solve(inp)
    assert out['history'][0]['guard_result'] is False
    from functional_tests.P031.checks import runtime_warnings
    runtime_warnings(out, inp, pathlib.Path('.'), {})


@pytest.mark.parametrize('guard', [
    {'op': 'and', 'operands': []}, {'op': 'or', 'operands': []}, {'op': 'not', 'operands': []},
    {'op': 'not', 'operands': [{'op': 'eq', 'left': 1, 'right': 1}] * 2},
    {'op': 'eq', 'left': 1}, {'op': 'eq', 'left': 1, 'right': 1, 'extra': True},
    {'op': 'eq', 'left': 'context.', 'right': 1},
])
def test_guard_arity_and_closed_grammar_are_validated_before_script(solve, guard):
    with pytest.raises(ValueError):
        solve({'machine': {'name': 'm', 'initial': 'a', 'states': ['a'], 'transitions': [
            {'from': 'a', 'event': 'go', 'to': 'a', 'guard': guard}]}, 'script': []})
