from functional_tests.shared.jsonutil import json_equal
def violations(actual, input_data, workdir, args):
    for index, expected in zip(args.get('indices', range(len(args['results']))), args['results']):
        observed = actual['results'][index]['violations']
        assert json_equal(len(observed), len(expected))
        for violation, want in zip(observed, expected):
            for key, value in want.items(): assert json_equal(violation[key], value)
            assert type(violation['message']) is str and violation['message'].strip()


def summary_accounting(actual, input_data, workdir, args):
    summary = actual['summary']; results = actual['results']
    assert json_equal(summary['contracts_checked'], len(input_data['contracts'])) and json_equal(summary['calls_checked'], len(results))
    assert json_equal(summary['passed'], sum((r['valid'] for r in results))) and json_equal(summary['failed'], sum((not r['valid'] for r in results)))
    assert json_equal([c['name'] for c in summary['by_contract']], sorted((c['name'] for c in input_data['contracts'])))
    for contract in summary['by_contract']:
        matching = [r for r in results if r['contract'] == contract['name']]
        assert json_equal(contract['calls_checked'], len(matching)) and json_equal(contract['passed'], sum((r['valid'] for r in matching)))
        assert json_equal(contract['failed'], sum((not r['valid'] for r in matching))) and json_equal(contract['valid'], json_equal(contract['failed'], 0))


def declaration_reports(actual, input_data, workdir, args):
    assert json_equal([c['name'] for c in actual['contract_validation']], [c['name'] for c in input_data['contracts']])
    assert all((c['valid'] is True and json_equal(c['errors'], []) for c in actual['contract_validation']))
