from functional_tests.P028._common import json_chain
import json
import pathlib

import pytest

from functional_tests.shared.jsonutil import json_equal, assert_matches

from functional_tests.shared.case_runner import load_cases
from functional_tests.P030.checks import assert_time, no_plaintext_persisted_tokens

_PUBLIC_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "public_cases.json")
_HIDDEN_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")

PUBLIC = [c["input"] for c in _PUBLIC_CASES if c.get("expect_error") is None]
HIDDEN = [c["input"] for c in _HIDDEN_CASES if c.get("expect_error") is None]
ALL_INPUTS = PUBLIC + HIDDEN
ERROR_CASES = [c for c in _PUBLIC_CASES + _HIDDEN_CASES if c.get("expect_error")]

BASE_CONFIG = {
    "ttl_seconds": 3600,
    "idle_timeout_seconds": 900,
    "max_sessions_per_user": 5,
    "seed": 7,
}


def _solve_input(*operations, sessions=None, issuance_state=None, **config_overrides):
    config = {**BASE_CONFIG, **config_overrides}
    payload = {
        "now": "2026-08-01T12:00:00Z",
        "config": config,
        "operations": list(operations),
    }
    if sessions is not None:
        payload["initial_sessions"] = sessions
        payload["issuance_state"] = issuance_state
    return payload


def _create(user, at, metadata=None):
    op = {"op": "create", "user_id": user, "at": at}
    if metadata is not None:
        op["metadata"] = metadata
    else:
        op["metadata"] = {}
    return op


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(solve, inp):
    assert json_equal(solve(inp), solve(inp))


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P030.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


@pytest.mark.parametrize('requirement', ['FR-01', 'FR-04'], ids=lambda value: value)
def test_create_validate_happy_path(solve, requirement):
    out = solve(_solve_input(_create('u1', '2026-08-01T10:00:00Z', {'flag': True})))
    result = out['results'][0]; token = result['token']; session = out['sessions'][0]
    if requirement is None or requirement == 'FR-01':
        assert isinstance(token, str) and token and json_equal(result['session_id'], session['session_id'])
        assert json_equal(session['user_id'], 'u1')
        assert_time(session['created_at'], '2026-08-01T10:00:00Z')
        assert_time(session['last_active_at'], '2026-08-01T10:00:00Z')
        assert_time(session['expires_at'], '2026-08-01T11:00:00Z')
    if requirement is None or requirement == 'FR-04':
        validated = solve(_solve_input({'op': 'validate', 'token': token, 'at': '2026-08-01T10:00:00Z'}, sessions=out['sessions'], issuance_state=out['issuance_state']))
        assert validated['results'][0]['valid'] is True and validated['results'][0]['reason'] is None


def test_expiry_boundary_inclusive(solve):
    out = solve(_solve_input(_create("u1", "2026-08-01T10:00:00Z")))
    token = out["results"][0]["token"]
    sessions = out["sessions"]
    at_expiry = solve(
        _solve_input(
            {"op": "validate", "token": token, "at": "2026-08-01T11:00:00Z"},
            sessions=sessions, issuance_state=out["issuance_state"],
        )
    )
    assert at_expiry["results"][0]["valid"] is True
    after = solve(
        _solve_input(
            {"op": "validate", "token": token, "at": "2026-08-01T11:00:01Z"},
            sessions=sessions, issuance_state=out["issuance_state"],
        )
    )
    assert after["results"][0]["valid"] is False
    assert json_equal(after['results'][0]['reason'], 'expired')


def test_refresh_rotation_invalidates_old_token(solve):
    out = solve(_solve_input(_create("u1", "2026-08-01T10:00:00Z")))
    token = out["results"][0]["token"]
    refreshed = solve(
        _solve_input(
            {"op": "refresh", "token": token, "at": "2026-08-01T10:10:00Z"},
            sessions=out["sessions"], issuance_state=out["issuance_state"],
        )
    )
    new_token = refreshed["results"][0]["token"]
    assert not json_equal(new_token, token)
    refreshed_sessions = refreshed["sessions"]
    old_check = solve(
        _solve_input(
            {"op": "validate", "token": token, "at": "2026-08-01T10:11:00Z"},
            sessions=refreshed_sessions, issuance_state=refreshed["issuance_state"],
        )
    )
    new_check = solve(
        _solve_input(
            {"op": "validate", "token": new_token, "at": "2026-08-01T10:11:00Z"},
            sessions=refreshed_sessions, issuance_state=refreshed["issuance_state"],
        )
    )
    assert old_check["results"][0]["valid"] is False
    assert new_check["results"][0]["valid"] is True


def test_idle_timeout_boundary_inclusive(solve):
    out = solve(_solve_input(_create("u1", "2026-08-01T10:00:00Z")))
    token = out["results"][0]["token"]
    sessions = out["sessions"]
    at_boundary = solve(
        _solve_input(
            {"op": "refresh", "token": token, "at": "2026-08-01T10:15:00Z"},
            sessions=sessions, issuance_state=out["issuance_state"],
        )
    )
    assert json_equal(at_boundary['results'][0]['outcome'], 'ok')
    over = solve(
        _solve_input(
            {"op": "refresh", "token": token, "at": "2026-08-01T10:15:01Z"},
            sessions=sessions, issuance_state=out["issuance_state"],
        )
    )
    assert json_equal(over['results'][0]['outcome'], 'invalid')


def test_revoke_twice(solve):
    out = solve(_solve_input(_create("u1", "2026-08-01T10:00:00Z")))
    token = out["results"][0]["token"]
    first = solve(
        _solve_input(
            {"op": "revoke", "token": token, "at": "2026-08-01T10:05:00Z"},
            sessions=out["sessions"], issuance_state=out["issuance_state"],
        )
    )
    assert json_equal(first['results'][0]['outcome'], 'ok')
    second = solve(
        _solve_input(
            {"op": "revoke", "token": token, "at": "2026-08-01T10:06:00Z"},
            sessions=first["sessions"], issuance_state=first["issuance_state"],
        )
    )
    assert json_equal(second['results'][0]['outcome'], 'not_found_or_revoked')


def test_revoked_token_validate_reason_and_sequence_preservation(solve):
    first = solve(_solve_input(_create('u', '2026-08-01T10:00:00Z')))
    token = first['results'][0]['token']
    revoked = solve(_solve_input({'op':'revoke','token':token,'at':'2026-08-01T10:01:00Z'}, sessions=first['sessions'], issuance_state=first['issuance_state']))
    validated = solve(_solve_input({'op':'validate','token':token,'at':'2026-08-01T10:02:00Z'}, sessions=revoked['sessions'], issuance_state=revoked['issuance_state']))
    assert validated['results'][0]['valid'] is False and json_equal(validated['results'][0]['reason'], 'revoked')
    assert json_equal(validated['issuance_state']['next_sequence'], first['issuance_state']['next_sequence'])


def test_digest_invariant_no_plaintext_tokens(solve):
    out = solve(
        _solve_input(
            _create("u1", "2026-08-01T10:00:00Z"),
            _create("u2", "2026-08-01T10:01:00Z"),
            {"op": "list_user", "user_id": "u1", "at": "2026-08-01T10:02:00Z"},
        )
    )
    tokens = [r["token"] for r in out["results"] if r.get("token")]
    assert all(isinstance(t, str) and t for t in tokens)
    no_plaintext_persisted_tokens(out, tokens)


def test_token_uniqueness(solve):
    out = solve(
        _solve_input(
            _create("u1", "2026-08-01T10:00:00Z"),
            _create("u1", "2026-08-01T10:01:00Z"),
            _create("u2", "2026-08-01T10:02:00Z"),
        )
    )
    tokens = [r["token"] for r in out["results"]]
    assert json_equal(len(tokens), len(set(tokens)))


def test_issuance_continuation_counts_refresh_and_never_regresses_after_eviction(solve):
    first = solve(_solve_input(_create('u', '2026-08-01T10:00:00Z'), max_sessions_per_user=1))
    token = first['results'][0]['token']; assert_matches(first['issuance_state'], {'next_sequence': 1})
    failed = solve(_solve_input({'op': 'refresh', 'token': 'missing', 'at': '2026-08-01T10:01:00Z'}, sessions=first['sessions'], issuance_state=first['issuance_state'], max_sessions_per_user=1))
    assert json_equal(failed['issuance_state']['next_sequence'], first['issuance_state']['next_sequence'])
    refreshed = solve(_solve_input({'op': 'refresh', 'token': token, 'at': '2026-08-01T10:02:00Z'}, sessions=first['sessions'], issuance_state=first['issuance_state'], max_sessions_per_user=1))
    assert_matches(refreshed['issuance_state'], {'next_sequence': 2}); assert json_equal(refreshed['sessions'][0]['token_sequence'], 1)
    assert not json_equal(refreshed['results'][0]['token'], token)
    evicted = solve(_solve_input(_create('u', '2026-08-01T10:03:00Z'), sessions=refreshed['sessions'], issuance_state=refreshed['issuance_state'], max_sessions_per_user=1))
    assert_matches(evicted['issuance_state'], {'next_sequence': 3})
    assert json_equal(len(evicted['sessions']), 2) and json_equal(sum((s['revoked'] for s in evicted['sessions'])), 1)
    assert json_equal(sorted((s['token_sequence'] for s in evicted['sessions'])), [1, 2])


@pytest.mark.parametrize('requirement', ['FR-08', 'FR-09', 'FR-10'], ids=lambda value: value)
def test_eviction_audit_precedes_create_and_list_retains_revoked(solve, requirement):
    first = solve(_solve_input(_create('u', '2026-08-01T10:00:00Z'), _create('u', '2026-08-01T10:01:00Z'), max_sessions_per_user=1))
    old, new = [r['session_id'] for r in first['results']]
    if requirement is None or requirement == 'FR-08':
        assert json_equal(first['results'][1]['outcome'], 'evicted')
        assert next((s for s in first['sessions'] if json_equal(s['session_id'], old)))['revoked'] is True
        assert next((s for s in first['sessions'] if json_equal(s['session_id'], new)))['revoked'] is False
        assert json_equal(first['audit'][1]['session_id'], old) and json_equal(first['audit'][1]['outcome'], 'evicted')
    if requirement is None or requirement == 'FR-09':
        listed = solve(_solve_input({'op': 'list_user', 'user_id': 'u', 'at': '2026-08-01T11:30:00Z'}, sessions=first['sessions'], issuance_state=first['issuance_state'], max_sessions_per_user=1))
        assert json_equal({s['session_id'] for s in listed['results'][0]['sessions']}, {old, new})
        assert all('token' not in s for s in listed['results'][0]['sessions'])
    if requirement is None or requirement == 'FR-10':
        assert json_equal([a['session_id'] for a in first['audit']], [old, old, new])
        assert json_equal([a['outcome'] for a in first['audit']], ['ok', 'evicted', 'evicted'])
        assert json_equal([r['op'] for r in first['results']], ['create', 'create'])


def test_validate_and_refresh_update_last_active_boundary(solve):
    first = solve(_solve_input(_create('u', '2026-08-01T10:00:00Z')))
    token = first['results'][0]['token']
    validated = solve(_solve_input({'op': 'validate', 'token': token, 'at': '2026-08-01T10:10:00Z'}, sessions=first['sessions'], issuance_state=first['issuance_state']))
    assert_time(validated['sessions'][0]['last_active_at'], '2026-08-01T10:10:00Z')
    refreshed = solve(_solve_input({'op': 'refresh', 'token': token, 'at': '2026-08-01T10:25:00Z'}, sessions=validated['sessions'], issuance_state=validated['issuance_state']))
    assert json_equal(refreshed['results'][0]['outcome'], 'ok')
    assert_time(refreshed['sessions'][0]['last_active_at'], '2026-08-01T10:25:00Z')


def test_only_explicit_refresh_extends_expiry(solve):
    first = solve(_solve_input(_create('u', '2026-08-01T10:00:00Z')))
    token = first['results'][0]['token']
    validated = solve(_solve_input({'op': 'validate', 'token': token, 'at': '2026-08-01T10:10:00Z'}, sessions=first['sessions'], issuance_state=first['issuance_state']))
    assert_time(validated['sessions'][0]['expires_at'], '2026-08-01T11:00:00Z')
    refreshed = solve(_solve_input({'op': 'refresh', 'token': token, 'at': '2026-08-01T10:25:00Z'}, sessions=validated['sessions'], issuance_state=validated['issuance_state']))
    assert_time(refreshed['sessions'][0]['expires_at'], '2026-08-01T11:25:00Z')


@pytest.mark.parametrize('bad', ['missing', 'regressed', 'duplicate'])
def test_invalid_issuance_state_is_rejected(solve, bad):
    first = solve(_solve_input(_create('u', '2026-08-01T10:00:00Z'), _create('v', '2026-08-01T10:00:00Z')))
    import copy
    # Start from a legal continuation. An empty operations list would independently
    # require ValueError and mask implementations that ignore the corrupted state.
    inp = _solve_input({'op': 'list_user', 'user_id': 'u', 'at': '2026-08-01T10:01:00Z'},
                       sessions=copy.deepcopy(first['sessions']), issuance_state=dict(first['issuance_state']))
    if bad == 'missing': inp.pop('issuance_state')
    elif bad == 'regressed': inp['issuance_state']['next_sequence'] = 1
    else: inp['initial_sessions'][1]['token_sequence'] = inp['initial_sessions'][0]['token_sequence']
    with pytest.raises(ValueError): solve(inp)
