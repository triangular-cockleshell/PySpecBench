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


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(solve, inp):
    assert json_equal(solve(inp), solve(inp))


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P037.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-03', 'FR-10'], ids=lambda value: value)
def test_state_round_trip(solve, requirement):
    outcome = {'status': 'ok', 'response': [42, True, None]}
    first = solve(_input([{'op': 'start', 'key': 'k', 'request_hash': 'h', 'timestamp': 100},
                          {'op': 'complete', 'key': 'k', 'request_hash': 'h', 'timestamp': 101, 'outcome': outcome}]))
    continued = solve(_input([{'op': 'get', 'key': 'k', 'request_hash': 'h', 'timestamp': 102}], first['state']))
    if requirement is None or requirement == 'FR-02':
        assert json_equal(first['state']['keys']['k']['status'], 'completed')
        assert json_equal(first['state']['keys']['k']['outcome'], outcome)
    if requirement is None or requirement == 'FR-03':
        assert continued['results'][0]['found'] is True and json_equal(continued['results'][0]['status'], 'completed')
        assert json_equal(continued['results'][0]['outcome'], outcome)
    if requirement is None or requirement == 'FR-10':
        assert json_equal(continued['state'], first['state'])


def test_idempotence_never_changes_state(solve):
    base = {
        "default_ttl_seconds": 3600,
        "timestamp_format": "iso",
        "state": {"keys": {}},
        "operations": [
            {"op": "start", "key": "k", "request_hash": "h", "timestamp": "2026-08-01T10:00:00Z", "ttl_seconds": None, "outcome": None}
        ],
    }
    first = solve(base)
    second = solve(
        {
            **base,
            "state": first["state"],
            "operations": [
                {"op": "start", "key": "k", "request_hash": "h", "timestamp": "2026-08-01T10:00:10Z", "ttl_seconds": None, "outcome": None}
            ],
        }
    )
    assert json_equal(second['state'], first['state'])


def test_stats_consistency(solve):
    from datetime import datetime, timezone
    def seconds(value):
        return value if type(value) is int else int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    for inp in ALL_INPUTS:
        for index, operation in enumerate(inp["operations"]):
            if operation["op"] != "stats": continue
            prefix = dict(inp, operations=inp["operations"][:index + 1])
            out = solve(prefix); records = out["state"]["keys"]
            supplied = operation.get("timestamp")
            at = seconds(supplied if supplied is not None else max((r["started_at"] for r in records.values()), default=0, key=seconds))
            expected = {"in_progress": 0, "completed": 0, "expired": 0, "total": len(records)}
            for record in records.values():
                category = "expired" if at > seconds(record["started_at"]) + record["ttl_seconds"] else record["status"]
                expected[category] += 1
            assert_matches(out['results'][-1]['stats'], expected)


def test_get_missing_key(solve):
    out = solve(
        {
            "default_ttl_seconds": 3600,
            "timestamp_format": "iso",
            "state": {"keys": {}},
            "operations": [
                {"op": "get", "key": "never", "request_hash": "h", "timestamp": "2026-08-01T10:00:00Z", "ttl_seconds": None, "outcome": None}
            ],
        }
    )
    r = out["results"][0]
    assert r["found"] is False
    assert json_equal(r['status'], 'absent')
    assert r["outcome"] is None


def _input(operations, state=None, **extra):
    return {"default_ttl_seconds": 10, "timestamp_format": "epoch", "state": state or {"keys": {}}, "operations": operations, **extra}


@pytest.mark.parametrize('requirement', ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-05', 'FR-06'], ids=lambda value: value)
def test_expiry_precedes_hash_conflict_and_live_boundary(solve, requirement):
    first = solve(_input([{'op': 'start', 'key': 'k', 'request_hash': 'old', 'timestamp': 100}])); state = first['state']
    live = solve(_input([{'op': 'get', 'key': 'k', 'request_hash': 'old', 'timestamp': 110}], state))
    absent = solve(_input([{'op': 'get', 'key': 'k', 'request_hash': 'new', 'timestamp': 111}], state))
    restarted = solve(_input([{'op': 'start', 'key': 'k', 'request_hash': 'new', 'timestamp': 111}], state))
    if requirement is None or requirement == 'FR-01':
        record = restarted['state']['keys']['k']
        assert json_equal(record['request_hash'], 'new') and json_equal(record['started_at'], 111) and json_equal(record['status'], 'in_progress')
    if requirement is None or requirement == 'FR-02':
        with pytest.raises(ValueError): solve(_input([{'op': 'complete', 'key': 'k', 'request_hash': 'old', 'timestamp': 111, 'outcome': {'status': 'ok', 'response': None}}], state))
    if requirement is None or requirement == 'FR-03':
        assert live['results'][0]['found'] is True and json_equal(live['results'][0]['status'], 'in_progress')
        assert live['results'][0]['outcome'] is None
        assert absent['results'][0]['found'] is False and json_equal(absent['results'][0]['status'], 'absent')
    if requirement is None or requirement == 'FR-04':
        with pytest.raises(ValueError): solve(_input([{'op': 'get', 'key': 'k', 'request_hash': 'new', 'timestamp': 110}], state))
        assert absent['results'][0]['found'] is False
    if requirement is None or requirement == 'FR-05':
        stats = solve(_input([{'op': 'stats', 'timestamp': 110}, {'op': 'stats', 'timestamp': 111}], state))['results']
        assert json_equal(stats[0]['stats']['expired'], 0) and json_equal(stats[1]['stats']['expired'], 1)
        assert json_equal(stats[1]['stats']['total'], 1)
    if requirement is None or requirement == 'FR-06':
        assert json_equal(first['state']['keys']['k']['ttl_seconds'], 10)
        with pytest.raises(ValueError): solve(_input([], default_ttl_seconds=True))


@pytest.mark.parametrize('requirement', ['FR-08', 'FR-09'], ids=lambda value: value)
def test_default_clock_includes_all_records_and_empty_nonstart_epoch(solve, requirement):
    state = solve(_input([{'op': 'start', 'key': 'a', 'request_hash': 'h', 'timestamp': 100},
                          {'op': 'start', 'key': 'b', 'request_hash': 'h', 'timestamp': 120}]))['state']
    out = solve(_input([{'op': 'stats'}, {'op': 'start', 'key': 'c', 'request_hash': 'h'}], state))
    if requirement is None or requirement == 'FR-09':
        assert_matches(out['results'][0]['stats'], {'in_progress': 1, 'completed': 0, 'expired': 1, 'total': 2})
    if requirement is None or requirement == 'FR-08':
        purged = solve(_input([{'op': 'purge_expired'}], state))
        assert json_equal(purged['results'][0]['removed'], 1) and json_equal(set(purged['state']['keys']), {'b'})
        assert json_equal(solve(_input([{'op': 'purge_expired'}]))['results'][0]['removed'], 0)


@pytest.mark.parametrize('requirement', ['FR-07', 'FR-08', 'FR-09'], ids=lambda value: value)
def test_delete_purge_and_stats_counts_are_disjoint(solve, requirement):
    operations = [{'op': 'start', 'key': key, 'request_hash': 'h', 'timestamp': 100} for key in ('a', 'b', 'c')]
    operations += [{'op': 'complete', 'key': 'b', 'request_hash': 'h', 'timestamp': 101, 'outcome': None},
                   {'op': 'delete', 'key': 'c'}, {'op': 'delete', 'key': 'c'}, {'op': 'stats', 'timestamp': 110},
                   {'op': 'stats', 'timestamp': 111}, {'op': 'purge_expired', 'as_of': 111, 'timestamp': 100}, {'op': 'stats', 'timestamp': 111}]
    out = solve(_input(operations))
    if requirement is None or requirement == 'FR-07':
        assert json_equal([r['removed'] for r in out['results'] if json_equal(r['op'], 'delete')], [1, 0])
    if requirement is None or requirement == 'FR-08':
        assert json_equal(next((r['removed'] for r in out['results'] if json_equal(r['op'], 'purge_expired'))), 2)
        assert json_equal(out['state']['keys'], {})
    if requirement is None or requirement == 'FR-09':
        assert_matches([r['stats'] for r in out['results'] if 'stats' in r], [
            {'in_progress': 1, 'completed': 1, 'expired': 0, 'total': 2},
            {'in_progress': 0, 'completed': 0, 'expired': 2, 'total': 2},
            {'in_progress': 0, 'completed': 0, 'expired': 0, 'total': 0}])


def test_timestamp_output_format_is_independent_of_input_format(solve):
    out = solve(_input([{"op": "start", "key": "k", "request_hash": "h", "timestamp": "2026-06-02T00:00:00Z"}]))
    assert json_equal(out['state']['keys']['k']['started_at'], 1780358400)
    iso = solve(_input([], out["state"], timestamp_format="iso"))
    assert json_equal(iso['state']['keys']['k']['started_at'], '2026-06-02T00:00:00Z')


@pytest.mark.parametrize("field,value", [("timestamp", True), ("timestamp", 1.5), ("timestamp", "2026-06-02T00:00:00.5Z"), ("ttl_seconds", False), ("ttl_seconds", 0)], ids=["timestamp_bool", "timestamp_fractional", "timestamp_fractional_iso", "ttl_bool", "ttl_zero"])
def test_fixed_seconds_and_ttl_validation(solve, field, value):
    op = {"op": "start", "key": "k", "request_hash": "h", "timestamp": 100, field: value}
    with pytest.raises(ValueError): solve(_input([op]))


def test_effective_clock_for_omitted_timestamps(solve):
    state = solve(_input([{'op':'start','key':'a','request_hash':'h','timestamp':100},
                          {'op':'start','key':'b','request_hash':'h','timestamp':120}]))['state']
    continued = solve(_input([{'op':'start','key':'c','request_hash':'h'}], state))
    assert continued['state']['keys']['c']['started_at'] == 120
    with pytest.raises(ValueError): solve(_input([{'op':'start','key':'k','request_hash':'h'}]))
