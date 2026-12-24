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

WRITABLE = {"exclusive", "modified"}


def _large_input(events=20000):
    evs = []
    for i in range(events):
        evs.append(
            {
                "t": i,
                "cache": i % 8,
                "op": "read" if i % 3 else "write",
                "address": f"line-{i % 50}",
            }
        )
    return {"num_caches": 8, "events": evs}


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(solve, inp):
    assert json_equal(solve(inp), solve(inp))


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P035.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


def test_hits_misses_sum_to_read_write_events(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        read_write = sum(1 for e in inp["events"] if e["op"] in ("read", "write"))
        assert json_equal(out['stats']['hits'] + out['stats']['misses'], read_write)


def test_single_writer_invariant(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        assert json_equal(out['violations'], [])
        for address, caches in out["final_states"].items():
            writable = [state for state in caches.values() if state in WRITABLE]
            assert len(writable) <= 1


def test_bus_message_counts_match_trace(solve):
    for inp in ALL_INPUTS:
        out = solve(inp)
        assert json_equal(out['stats']['bus_messages'], sum((1 for e in out['trace'] if e['bus_message'] is not None)))
        assert json_equal(out['stats']['writebacks'], sum((1 for e in out['trace'] if json_equal(e['op'], 'evict') and json_equal(e['old_state'], 'modified'))))


def test_invalid_line_evict_is_legal(solve):
    inp = {
        "num_caches": 1,
        "events": [
            {"t": 0, "cache": 0, "op": "evict", "address": "X"},
            {"t": 1, "cache": 0, "op": "read", "address": "X"},
        ],
    }
    out = solve(inp)
    assert json_equal(out['violations'], [])
    assert json_equal(len(out['trace']), 2)


@pytest.mark.parametrize('requirement', ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-05', 'FR-06', 'FR-07', 'FR-09'], ids=lambda value: value)
def test_fixed_protocol_transition_oracle(solve, workdir, requirement):
    from functional_tests.P035 import checks
    events = [
        {'t': 0, 'cache': 0, 'op': 'evict', 'address': 'X'},
        {'t': 0, 'cache': 0, 'op': 'read', 'address': 'X'},
        {'t': 1, 'cache': 0, 'op': 'read', 'address': 'X'},
        {'t': 2, 'cache': 0, 'op': 'write', 'address': 'X'},
        {'t': 3, 'cache': 1, 'op': 'read', 'address': 'X'},
        {'t': 4, 'cache': 1, 'op': 'write', 'address': 'X'},
        {'t': 5, 'cache': 1, 'op': 'evict', 'address': 'X'},
        {'t': 6, 'cache': 0, 'op': 'read', 'address': ''},
        {'t': 7, 'cache': 0, 'op': 'evict', 'address': ''},
    ]
    inp = {'num_caches': 2, 'events': events}
    names = {'FR-01': 'initial_states', 'FR-02': 'read_transitions', 'FR-03': 'write_transitions', 'FR-04': 'eviction_transitions',
             'FR-05': 'trace_metadata', 'FR-06': 'hit_miss_counters', 'FR-07': 'bus_counters', 'FR-09': 'final_states'}
    getattr(checks, names[requirement])(solve(inp), inp, workdir, {})


@pytest.mark.parametrize('states,addresses', [
    ({'a': {'0': 'exclusive', '1': 'modified'}}, ['a']),
    ({'a': {'0': 'modified', '1': 'shared'}}, ['a']),
    ({'a': {'0': 'exclusive', '1': 'shared', '2': 'shared'}}, ['a']),
    ({'a': {'0': 'shared', '1': 'shared'}, 'b': {'0': 'exclusive'}}, []),
    ({'z': {'0': 'modified', '1': 'shared'}, 'a': {'0': 'exclusive', '1': 'exclusive'}}, ['a', 'z']),
    ({'\u00e9': {'0': 'modified', '1': 'shared'}, '': {'0': 'exclusive', '1': 'shared'},
      'z': {'0': 'exclusive', '1': 'exclusive'}}, ['', 'z', '\u00e9']),
])
def test_independent_invalid_state_checker(check_invariants, states, addresses):
    out = check_invariants({'states': states, 'event_index': 7})
    assert json_equal([v['address'] for v in out['violations']], addresses)
    assert all((json_equal(v['event_index'], 7) and type(v['description']) is str and v['description'].strip() for v in out['violations']))


@pytest.mark.parametrize('invalid', [
    {'states': [], 'event_index': 0},
    {'states': {'a': []}, 'event_index': 0},
    {'states': {'a': {'0': 'unknown'}}, 'event_index': 0},
    {'states': {'a': {'01': 'shared'}}, 'event_index': 0},
    {'states': {}, 'event_index': True},
    {'states': {}, 'event_index': -1},
    {'states': {}, 'event_index': 0.5},
])
def test_invariant_checker_input_validation(check_invariants, invalid):
    with pytest.raises(ValueError): check_invariants(invalid)


@pytest.mark.parametrize('field,value', [('num_caches', True), ('num_caches', 1.5), ('t', True), ('t', -1), ('cache', True)])
def test_event_integer_validation(solve, field, value):
    inp = {'num_caches': 1, 'events': [{'t': 0, 'cache': 0, 'op': 'read', 'address': 'X'}]}
    if field == 'num_caches': inp[field] = value
    else: inp['events'][0][field] = value
    with pytest.raises(ValueError): solve(inp)
