from functional_tests.P028._common import integer, json_value, keys, text


def validate_output(actual, input_data, workdir):
    json_value(actual)
    if 'a' in input_data and 'b' in input_data:
        keys(actual, ('ordering',)); assert type(actual['ordering']) is int and actual['ordering'] in (-1, 0, 1); return
    keys(actual, ('results', 'summary', 'contract_validation'))
    assert type(actual['results']) is list and type(actual['contract_validation']) is list
    assert len(actual['results']) == len(input_data['calls'])
    for result in actual['results']:
        keys(result, ('label', 'contract', 'valid', 'violations')); text(result['label'], nullable=True); text(result['contract'], nullable=True)
        assert type(result['violations']) is list
        assert type(result['valid']) is bool and result['valid'] == (not result['violations'])
        for violation in result['violations']:
            keys(violation, ('kind', 'path', 'message')); text(violation['kind'], nonempty=True); text(violation['path']); text(violation['message'], nonempty=True)
    summary = actual['summary']; keys(summary, ('contracts_checked', 'calls_checked', 'passed', 'failed', 'by_contract'))
    for name in ('contracts_checked', 'calls_checked', 'passed', 'failed'): integer(summary[name])
    assert type(summary['by_contract']) is list
    for contract in summary['by_contract']:
        keys(contract, ('name', 'calls_checked', 'passed', 'failed', 'valid'))
        for name in ('calls_checked', 'passed', 'failed'): integer(contract[name])
        assert type(contract['valid']) is bool
    assert len(actual['contract_validation']) == len(input_data['contracts'])
    for entry in actual['contract_validation']:
        keys(entry, ('name', 'valid', 'errors')); text(entry['name'], nonempty=True)
        assert type(entry['valid']) is bool and type(entry['errors']) is list
