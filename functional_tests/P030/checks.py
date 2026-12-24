from functional_tests.shared.jsonutil import json_equal, assert_matches
from datetime import datetime, timedelta
from fractions import Fraction
import re

TIME_FIELDS = frozenset(('created_at', 'expires_at', 'last_active_at', 'at'))


def utc_instant(value):
    """Project timestamps must be UTC-Z, but the contract does not fix precision."""
    assert isinstance(value, str) and value.endswith('Z'), 'Timestamp must use UTC Z notation'
    try:
        result = datetime.fromisoformat(value)
    except (ValueError, OverflowError) as error:
        raise AssertionError('Invalid returned timestamp') from error
    assert result.utcoffset() == timedelta(0), 'Timestamp must be timezone-aware UTC'
    return result


def assert_time(actual, expected):
    actual_time = utc_instant(actual)
    expected_time = datetime.fromisoformat(expected)
    # datetime rounds its representation down to microsecond precision. The
    # public contract fixes no output precision, so compare any fractional
    # seconds exactly instead of treating a sub-microsecond change as equal.
    def fraction(value, parsed):
        match = re.search(r'[T ](?:\d{2}:\d{2}:\d{2}|\d{6})[.,](\d+)(?:Z|[+-]\d{2}:?\d{2})$', value)
        return (Fraction(int(match[1]), 10 ** len(match[1])) if match
                else Fraction(parsed.microsecond, 1_000_000))
    assert actual_time.replace(microsecond=0) == expected_time.replace(microsecond=0), 'Timestamp denotes the wrong instant'
    assert fraction(actual, actual_time) == fraction(expected, expected_time), 'Timestamp denotes the wrong fractional instant'


def _partial_report(actual, expected, field=None):
    if field == 'metadata':
        assert json_equal(actual, expected), 'User metadata must be preserved exactly'
        return
    if field in TIME_FIELDS:
        return assert_time(actual, expected)
    if isinstance(expected, dict):
        assert isinstance(actual, dict) and set(expected) <= set(actual)
        for key, value in expected.items():
            _partial_report(actual[key], value, key)
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected)
        if field == 'sessions':
            # No inventory/list-user array order is specified. Match full
            # expected projections without treating array position as identity.
            def match(left, right):
                if not right:
                    return not left
                for index, candidate in enumerate(left):
                    try:
                        _partial_report(candidate, right[0])
                    except AssertionError:
                        continue
                    if match(left[:index] + left[index + 1:], right[1:]):
                        return True
                return False
            assert match(actual, expected), 'Session inventory projection differs'
        else:
            for got, want in zip(actual, expected):
                _partial_report(got, want)
    else:
        assert_matches(actual, expected)


def report_expectation(actual, input_data, workdir, args):
    """Preserve old case fields while accepting equivalent UTC fractional precision."""
    _partial_report(actual, args['expected'])


def inventory_projection(actual, input_data, workdir, args):
    fields = args['fields']
    got = [{field: record[field] for field in fields} for record in actual['sessions']]
    _partial_report(got, args['records'], 'sessions')


def eviction_audit(actual, input_data, workdir, args):
    cursor = 0
    for operation, result in zip(input_data['operations'], actual['results']):
        if result['op'] == 'create' and result['outcome'] == 'evicted':
            event = actual['audit'][cursor]
            assert json_equal(event['op'], 'create') and json_equal(event['outcome'], 'evicted')
            assert not json_equal(event['session_id'], result['session_id']) and json_equal(event['user_id'], operation['user_id'])
            assert any((json_equal(s['session_id'], event['session_id']) and s['revoked'] for s in actual['sessions']))
            cursor += 1
        event = actual['audit'][cursor]
        assert json_equal(event['op'], operation['op']) and json_equal(event['outcome'], result['outcome'])
        assert json_equal(event['session_id'], result['session_id'])
        cursor += 1
    assert json_equal(cursor, len(actual['audit']))


def unknown_token_validation(actual, input_data, workdir, args):
    """FR-04 fixes the validity/reason fields, not the ambiguous outcome token."""
    assert len(actual['results']) == 1
    result = actual['results'][0]
    assert result['valid'] is False
    assert json_equal(result['reason'], 'not_found')
    assert result['session_id'] is None


def unknown_token_outcome(actual, input_data, workdir, args):
    """Accept both readings of the frozen unknown-token outcome wording."""
    assert len(actual['results']) == 1
    result = actual['results'][0]
    assert result['outcome'] in ('invalid', 'not_found')
    assert result['token'] is None and result['sessions'] == []


def created_inventory(actual, input_data, workdir, args):
    """FR-01: bind each creation to its returned identity, independent of inventory order."""
    ids = [session['session_id'] for session in actual['sessions']]
    assert len(ids) == len(set(ids)), 'Duplicate session identity in inventory'
    inventory = {session['session_id']: session for session in actual['sessions']}
    created_ids = []
    for operation, result in zip(input_data['operations'], actual['results']):
        if operation['op'] != 'create':
            continue
        sid = result['session_id']
        assert isinstance(sid, str) and sid in inventory
        assert isinstance(result['token'], str) and result['token']
        created_ids.append(sid)
        record = inventory[sid]
        assert json_equal(record['user_id'], operation['user_id'])
        assert_time(record['created_at'], operation['at'])
        assert_time(record['last_active_at'], operation['at'])
        expiry = datetime.fromisoformat(operation['at']) + timedelta(seconds=input_data['config']['ttl_seconds'])
        expected_expiry = expiry.isoformat().replace('+00:00', 'Z')
        assert_time(record['expires_at'], expected_expiry)
    assert len(created_ids) == len(set(created_ids)), 'Creates reused a session identity'


def cap_no_eviction(actual, input_data, workdir, args):
    """FR-08 boundary: filling (not exceeding) the cap retains both active sessions."""
    create_results = [result for op, result in zip(input_data['operations'], actual['results']) if op['op']=='create']
    assert all(result['outcome']=='ok' for result in create_results)
    ids = [result['session_id'] for result in create_results]
    inventory_ids = [session['session_id'] for session in actual['sessions']]
    assert len(inventory_ids)==len(ids) and set(inventory_ids)==set(ids)
    assert all(session['revoked'] is False for session in actual['sessions'])


def cap_eviction(actual, input_data, workdir, args):
    """FR-08: compute eviction from input times and returned creation identities.

    The full inventory projection remains an API check. A malformed creation
    timestamp must not be charged again to otherwise correct cap behavior.
    """
    operations = input_data['operations']
    assert len(actual['results']) == len(operations)
    known = {}
    policy = input_data['config']
    for operation, result in zip(operations, actual['results']):
        assert operation['op'] == 'create', 'Trusted cap fixture requires only creates'
        now = datetime.fromisoformat(operation['at'])
        active = [(sid, entry) for sid, entry in known.items()
                  if entry['user_id'] == operation['user_id'] and not entry['revoked'] and now <= entry['expires_at']]
        evicts = len(active) >= policy['max_sessions_per_user']
        if evicts:
            victim, _ = min(active, key=lambda row: (row[1]['expires_at'], row[0]))
            known[victim]['revoked'] = True
        assert result['outcome'] == ('evicted' if evicts else 'ok')
        sid = result['session_id']
        assert isinstance(sid, str) and sid not in known
        known[sid] = {'user_id': operation['user_id'], 'revoked': False,
                      'expires_at': now + timedelta(seconds=policy['ttl_seconds'])}
    inventory = actual['sessions']
    assert len(inventory) == len(known) and {row['session_id'] for row in inventory} == set(known)
    for row in inventory:
        assert row['revoked'] is known[row['session_id']]['revoked'], 'Incorrect retained eviction state'


def no_plaintext_persisted_tokens(actual, tokens):
    """Check observable raw-token leakage without searching JSON syntax/substrings.

    User data and prescribed control/time values are not token-storage fields.
    A different string alone does not prove the digest is cryptographically one-way.
    """
    tokens = set(tokens)
    exempt = TIME_FIELDS | {'metadata', 'user_id', 'op', 'outcome', 'reason'}
    def visit(value, skip_fields=()):
        if isinstance(value, str):
            assert value not in tokens, 'Persisted system field contains a raw token'
        elif isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            for field, item in value.items():
                if field not in skip_fields:
                    visit(item)
    for row in actual['sessions'] + actual['audit']:
        visit(row, exempt)
