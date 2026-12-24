from functional_tests.P028._common import integer, json_value, keys, text
from functional_tests.P030.checks import utc_instant


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('results', 'sessions', 'audit', 'issuance_state'))
    for field in ('results', 'sessions', 'audit'): assert type(actual[field]) is list
    keys(actual['issuance_state'], ('next_sequence',)); integer(actual['issuance_state']['next_sequence'])
    assert len(actual['results']) == len(input_data['operations'])
    for result, op in zip(actual['results'], input_data['operations']):
        keys(result, ('op', 'session_id', 'token', 'valid', 'reason', 'outcome', 'sessions'))
        assert result['op'] == op['op']
        assert result['outcome'] in ('ok', 'invalid', 'not_found', 'not_found_or_revoked', 'evicted')
        text(result['session_id'], nullable=True); text(result['token'], nullable=True); text(result['reason'], nullable=True)
        assert result['valid'] is None or type(result['valid']) is bool
        if op['op'] not in ('create', 'refresh'): assert result['token'] is None
        assert type(result['sessions']) is list
        for session in result['sessions']:
            keys(session, ('session_id', 'user_id', 'created_at', 'expires_at', 'last_active_at', 'revoked'))
            for field in ('created_at', 'expires_at', 'last_active_at'): utc_instant(session[field])
    sequences = []
    for session in actual['sessions']:
        keys(session, ('session_id', 'user_id', 'created_at', 'expires_at', 'last_active_at', 'revoked', 'token_digest', 'token_sequence'))
        integer(session['token_sequence']); sequences.append(session['token_sequence'])
        assert type(session['revoked']) is bool
        for field in ('session_id', 'user_id', 'token_digest', 'created_at', 'expires_at', 'last_active_at'): text(session[field], nonempty=True)
        for field in ('created_at', 'expires_at', 'last_active_at'): utc_instant(session[field])
    assert len(sequences) == len(set(sequences))
    assert all(n < actual['issuance_state']['next_sequence'] for n in sequences)
    for event in actual['audit']:
        keys(event, ('op', 'session_id', 'user_id', 'at', 'outcome'))
        for field in ('op', 'at', 'outcome'): text(event[field], nonempty=True)
        utc_instant(event['at'])
