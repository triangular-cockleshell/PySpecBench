import re
from functional_tests.P028._common import integer, json_value, keys, text


def money(value):
    keys(value, ('amount', 'currency'), closed=True)
    text(value['amount']); text(value['currency'])
    assert re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value['amount'])
    assert re.fullmatch(r'[A-Z]{3}', value['currency'])


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('results',))
    assert type(actual['results']) is list and len(actual['results']) == len(input_data['operations'])
    for result, op in zip(actual['results'], input_data['operations']):
        assert result['op'] == op['op']
        field = {'allocate': 'parts', 'compare': 'ordering', 'serialize': 'json'}.get(op['op'], 'value')
        keys(result, ('op', field), closed=True)
        if op['op'] == 'format': text(result['value'], nonempty=True)
        elif field == 'parts':
            assert type(result['parts']) is list and len(result['parts']) == op['parts']
            for part in result['parts']: money(part)
        elif field == 'ordering': assert type(result[field]) is int and result[field] in (-1, 0, 1)
        else: money(result[field])
