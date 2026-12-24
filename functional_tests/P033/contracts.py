from functional_tests.P028._common import integer, json_value, keys, text


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('ok',), ('result',)); assert actual['ok'] is True
    result = actual.get('result', {})
    assert type(result) is dict
    command = input_data['command']
    if command == 'get': assert 'value' in result
    if command == 'list':
        keys(result, ('keys', 'count'))
        assert type(result['keys']) is list
        names = []
        for entry in result['keys']:
            keys(entry, ('key', 'payload_size_bytes', 'modified_at'))
            text(entry['key'], nonempty=True); integer(entry['payload_size_bytes']); integer(entry['modified_at'], 1)
            names.append(entry['key'])
        assert names == sorted(set(names))
        integer(result['count']); assert result['count'] == len(names)
    if command == 'export': text(result['bundle'], nonempty=True)
