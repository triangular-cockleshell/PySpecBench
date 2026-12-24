"""Document outcomes and rollback checks are separate from registry validation."""
from functional_tests.shared.jsonutil import json_equal


def document_envelopes(actual, input_data, workdir, args):
    assert json_equal(len(actual['documents']), len(input_data['documents']))
    assert all((json_equal(set(document), {'version', 'data'}) for document in actual['documents']))


def atomic_results(actual, input_data, workdir, args):
    for index, report in enumerate(actual['report']):
        if report['status'] == 'failed':
            assert json_equal(actual['documents'][index], input_data['documents'][index])
            assert json_equal(report['steps'], [])


def report_positions(actual, input_data, workdir, args):
    assert json_equal([r['index'] for r in actual['report']], list(range(len(input_data['documents']))))
    assert json_equal(len(actual['documents']), len(actual['report']))
    for document, report in zip(actual['documents'], actual['report']):
        if report['status'] != 'failed':
            assert json_equal(document['version'], input_data['target_version']) and report['reason'] is None
            assert json_equal(json_equal(report['status'], 'migrated'), bool(report['steps']))


def document_data_exact(actual, input_data, workdir, args):
    """The whole migrated user value must match, including keys and JSON types."""
    assert json_equal([document['data'] for document in actual['documents']], args['values'])
