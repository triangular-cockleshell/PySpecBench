from functional_tests.P028._common import json_value, keys


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('documents', 'report'))
    assert type(actual['documents']) is list and type(actual['report']) is list
    assert len(actual['documents']) == len(actual['report']) == len(input_data['documents'])
    reasons = {'unknown_schema', 'no_chain', 'ambiguous_chain', 'non_invertible_chain', 'path_error', 'unknown_field', 'schema_validation'}
    for index, (document, report) in enumerate(zip(actual['documents'], actual['report'])):
        keys(document, ('version', 'data'), closed=True); assert type(document['version']) is int
        keys(report, ('index', 'status', 'steps', 'reason')); assert report['index'] == index and type(report['index']) is int
        assert report['status'] in ('migrated', 'unchanged', 'failed') and type(report['steps']) is list
        if report['status'] == 'failed':
            assert report['reason'] in reasons
        else:
            assert report['reason'] is None
            if report['status'] == 'unchanged': assert report['steps'] == []
            else: assert report['steps'] and all(type(step) is str and '->' in step for step in report['steps'])
