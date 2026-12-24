from functional_tests.P028._common import integer, json_value, keys


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('results', 'state'))
    assert type(actual['results']) is list
    keys(actual['state'], ('keys',)); assert type(actual['state']['keys']) is dict
    assert len(actual['results']) == len(input_data['operations'])
    for result, operation in zip(actual['results'], input_data['operations']):
        assert result['op'] == operation['op']
        if operation['op'] in ('start', 'complete', 'get'):
            assert result['status'] in ('in_progress', 'completed', 'absent') and type(result['found']) is bool
            if operation['op'] == 'get' and not result['found']:
                assert result['status'] == 'absent' and result['outcome'] is None
        if operation['op'] in ('delete', 'purge_expired'): integer(result['removed'])
        if operation['op'] == 'stats':
            keys(result['stats'], ('in_progress', 'completed', 'expired', 'total'))
            for name in ('in_progress', 'completed', 'expired', 'total'): integer(result['stats'][name])
    for record in actual['state']['keys'].values():
        keys(record, ('request_hash', 'status', 'started_at', 'ttl_seconds', 'outcome'))
        integer(record['ttl_seconds'], 1)
        if input_data.get('timestamp_format', 'iso') == 'epoch': assert type(record['started_at']) is int
        else: assert type(record['started_at']) is str and record['started_at'].endswith('Z') and '.' not in record['started_at']
