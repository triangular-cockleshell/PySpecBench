from functional_tests.P028._common import json_value, keys, text


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('final_state', 'history', 'visited_states', 'warnings', 'validation'))
    keys(actual['validation'], ('errors', 'warnings'))
    assert type(actual['validation']['errors']) is list
    for warnings in (actual['warnings'], actual['validation']['warnings']):
        assert type(warnings) is list
        for warning in warnings: text(warning, nonempty=True)
    assert type(actual['history']) is list and len(actual['history']) == len(input_data['script'])
    for event, entry in zip(input_data['script'], actual['history']):
        keys(entry, ('event', 'state_before', 'state_after', 'transitioned', 'guard_evaluated', 'guard_result', 'reason', 'log'))
        for field in ('event', 'state_before', 'state_after'): text(entry[field], nonempty=True)
        assert type(entry['transitioned']) is bool and type(entry['guard_evaluated']) is bool
        assert entry['guard_result'] is None or type(entry['guard_result']) is bool
        assert entry['reason'] in ('ok', 'guard_false', 'unhandled_event')
        text(entry['log'], nullable=True)
    text(actual['final_state'], nonempty=True)
    assert type(actual['visited_states']) is list
    for state in actual['visited_states']: text(state, nonempty=True)
