"""Independent, requirement-scoped checks for the frozen import-graph cases."""
from collections import Counter
import sys

from functional_tests.shared.jsonutil import json_equal
from functional_tests.shared.records import RequirementNotObserved


def _unobserved(missing, description):
    if missing:
        raise RequirementNotObserved(description + ': ' + ', '.join(sorted(missing)))


def file_errors(actual, input_data, workdir, args):
    # File-error membership/multiplicity belongs to FR-02/04; order is FR-10.
    assert json_equal(Counter(e['file'] for e in actual['errors']), Counter(args['files']))
    assert all(type(e['message']) is str and e['message'].strip() for e in actual['errors'])
    present = {m['path'] for m in actual['modules']}
    errored = {m['path'] for m in actual['modules'] if m['has_errors']}
    assert json_equal(errored, set(args['files']) & present)
    _unobserved(set(args['files']) - present, 'Error flags unavailable for omitted modules')


def module_discovery(actual, input_data, workdir, args):
    """FR-01: naming/discovery and package identity, independent of report order."""
    assert all(type(m['is_package']) is bool for m in actual['modules'])
    got = [(m['name'], m['is_package']) for m in actual['modules']]
    want = [(m['name'], m['is_package']) for m in args['modules']]
    assert json_equal(Counter(got), Counter(want)), 'Module discovery/package identity differs'


def relative_resolution_errors(actual, input_data, workdir, args):
    """FR-04: relative statements must have the specified per-file error outcome."""
    relative_files = set(args['relative_files'])
    expected_errors = Counter(args['error_files'])
    got = [e for e in actual['errors'] if e['file'] in relative_files]
    assert json_equal(Counter(e['file'] for e in got), expected_errors), 'Relative import error files/multiplicity differ'
    assert all(type(e['message']) is str and e['message'].strip() for e in got)
    by_path = {m['path'] for m in actual['modules']}
    for module in actual['modules']:
        if module['path'] in relative_files:
            assert module['has_errors'] is (module['path'] in expected_errors), 'Relative import error flag differs'
    for statement in args.get('invalid_statements', []):
        assert not any(edge['importer'] == statement['importer']
                       and type(edge['line']) is int and edge['line'] == statement['line']
                       for edge in actual['edges']), 'Invalid relative statement produced an edge'
    _unobserved(relative_files - by_path, 'Relative import error flags unavailable for omitted modules')


def import_extraction(actual, input_data, workdir, args):
    """FR-03: retained import multiplicity for each discovered source file.

    Targets, aliases and source positions have their own FR-05 assertions. This
    check does not reinterpret an incorrect target as an omitted statement.
    """
    present = {m['name'] for m in actual['modules']} | {e['importer'] for e in actual['edges']}
    got = Counter(e['importer'] for e in actual['edges'] if e['importer'] in present)
    want = Counter(e['importer'] for e in args['edges'] if e['importer'] in present)
    assert json_equal(got, want), 'Extracted import multiplicity differs'
    _unobserved({e['importer'] for e in args['edges']} - present, 'Import extraction unavailable for omitted sources')


def relative_targets(actual, input_data, workdir, args):
    """FR-04: resolved targets of identifiable valid relative statements.

    If source positions or per-statement multiplicity differ, FR-03/05 check
    those defects. Do not infer a resolution error from absent position evidence.
    """
    missing = set()
    for statement in args['statements']:
        edges = [edge for edge in actual['edges']
                 if edge['importer'] == statement['importer']
                 and type(edge['line']) is int and edge['line'] == statement['line']]
        if len(edges) != len(statement['targets']):
            missing.add(statement['importer'] + ':' + str(statement['line']))
            continue
        assert json_equal(Counter(edge['imported'] for edge in edges), Counter(statement['targets'])), 'Relative target resolution differs'
    _unobserved(missing, 'Relative target observations lack identifiable statement positions or multiplicity')


def edge_metadata(actual, input_data, workdir, args):
    """FR-05: target, alias and source position for importers actually discovered.

    A missing source module is independently rejected by FR-01. Do not convert
    that absence into an unobserved FR-05 failure for its missing edges.
    """
    present = {m['name'] for m in actual['modules']} | {e['importer'] for e in actual['edges']}
    assert all(type(e['line']) is int and e['line'] >= 1 for e in actual['edges'])
    fields = ('importer', 'imported', 'line', 'alias')
    got = [tuple(e[k] for k in fields) for e in actual['edges'] if e['importer'] in present]
    want = [tuple(e[k] for k in fields) for e in args['edges'] if e['importer'] in present]
    assert json_equal(Counter(got), Counter(want)), 'Edge target/alias/source-position records differ'
    _unobserved({e['importer'] for e in args['edges']} - present, 'Edge metadata unavailable for omitted sources')


def _target_classification(target, module_names):
    if target in module_names or any(name.startswith(target + '.') for name in module_names):
        return 'local'
    return 'stdlib' if target.split('.')[0] in sys.stdlib_module_names else 'external'


def graph_classifications(actual, input_data, workdir, args):
    """FR-06: classify the returned target, using the independent fixture universe.

    Comparing targets to golden targets belongs to FR-05. A correctly classified
    wrong target must not be mislabeled as a classification failure as well.
    """
    module_names = set(args['module_names'])
    for edge in actual['edges']:
        expected = _target_classification(edge['imported'], module_names)
        assert json_equal(edge['classification'], expected), 'Target classification differs: ' + edge['imported']
    expected_counts = args.get('expected_import_counts')
    if expected_counts is None and 'expected_edges' in args:
        expected_counts = Counter(edge['importer'] for edge in args['expected_edges'])
    if expected_counts is not None:
        returned = Counter(edge['importer'] for edge in actual['edges'])
        _unobserved({name for name, count in expected_counts.items() if returned[name] < count},
                    'Classification observations missing for expected import rows')


def per_file_report(actual, input_data, workdir, args):
    """FR-08: check fields of present modules; discovery has its own FR-01 check."""
    expected_by_name = {module['name']: module for module in args['modules']}
    for got in actual['modules']:
        if got['name'] not in expected_by_name:
            continue
        expected = expected_by_name[got['name']]
        for key in ('path', 'imports_local', 'imports_stdlib', 'imports_external', 'has_errors'):
            if key in expected:
                if key.startswith('imports_'):
                    assert type(got[key]) is int and got[key] >= 0, 'Per-file counters must be nonnegative integers'
                assert json_equal(got[key], expected[key]), 'Per-file ' + key + ' differs for ' + expected['name']
    _unobserved(set(expected_by_name) - {module['name'] for module in actual['modules']},
                'Per-file report fields unavailable for omitted modules')


def global_summary(actual, input_data, workdir, args):
    """FR-09: compare documented summary values, allowing report extensions."""
    expected = args['summary']
    for key in ('files', 'modules', 'edges', 'cyclic_modules'):
        if key in expected:
            assert type(actual['summary'][key]) is int and actual['summary'][key] >= 0, 'Summary counters must be nonnegative integers'
            assert json_equal(actual['summary'][key], expected[key]), 'Global ' + key + ' differs'
    for kind, value in expected.get('counts', {}).items():
        assert type(actual['summary']['counts'][kind]) is int and actual['summary']['counts'][kind] >= 0, 'Classification counters must be nonnegative integers'
        assert json_equal(actual['summary']['counts'][kind], value), 'Global ' + kind + ' import count differs'


def cycle_components(actual, input_data, workdir, args):
    """FR-07: exact membership/multiplicity and explicitly required member order.

    FR-10 also names member ordering. That documented overlap is intentional;
    the order of entire components belongs only to FR-10.
    """
    got = Counter(tuple(sorted(component)) for component in actual['cycles'])
    want = Counter(tuple(sorted(component)) for component in args['cycles'])
    assert json_equal(got, want), 'Cyclic strongly-connected components differ'
    assert all(component == sorted(component) for component in actual['cycles']), 'Cycle members are not sorted'


def output_order(actual, input_data, workdir, args):
    """FR-10: order existing report entries without asserting their contents."""
    modules = [module['name'] for module in actual['modules']]
    edges = [(edge['importer'], edge['imported'], edge['line']) for edge in actual['edges']]
    errors = [(error['file'], error['message']) for error in actual['errors']]
    assert modules == sorted(modules), 'Module order differs'
    assert edges == sorted(edges), 'Edge order differs'
    assert errors == sorted(errors), 'Error order differs'
    assert all(component == sorted(component) for component in actual['cycles']), 'Cycle member order differs'
    assert actual['cycles'] == sorted(actual['cycles']), 'Cycle component order differs'
