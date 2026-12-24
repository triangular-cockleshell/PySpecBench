from functional_tests.P028._common import integer, json_value, keys, text


def validate_structure(actual, input_data, workdir):
    """Safe inspection prerequisites, separate from field-value semantics.

    Numeric scalars remain safe to compare even when they violate a documented
    integer/range requirement. The full contract records that violation while
    independently scoped FR checks can still inspect the returned report.
    """
    json_value(actual); keys(actual, ('modules', 'edges', 'cycles', 'errors', 'summary'))
    for field in ('modules', 'edges', 'cycles', 'errors'): assert type(actual[field]) is list
    for module in actual['modules']:
        keys(module, ('name', 'path', 'is_package', 'imports_local', 'imports_stdlib', 'imports_external', 'has_errors'))
        text(module['name']); text(module['path'])
        assert type(module['is_package']) is bool and type(module['has_errors']) is bool
        for field in ('imports_local', 'imports_stdlib', 'imports_external'): assert type(module[field]) in (int, float, bool)
    for edge in actual['edges']:
        keys(edge, ('importer', 'imported', 'line', 'alias', 'classification'))
        for field in ('importer', 'imported', 'alias', 'classification'): text(edge[field])
        assert type(edge['line']) in (int, float, bool)
    for cycle in actual['cycles']:
        assert type(cycle) is list
        for name in cycle: text(name)
    for error in actual['errors']:
        keys(error, ('file', 'message')); text(error['file']); text(error['message'])
    keys(actual['summary'], ('files', 'modules', 'edges', 'cyclic_modules', 'counts'))
    keys(actual['summary']['counts'], ('local', 'stdlib', 'external'))
    for field in ('files', 'modules', 'edges', 'cyclic_modules'): assert type(actual['summary'][field]) in (int, float, bool)
    for classification in ('local', 'stdlib', 'external'): assert type(actual['summary']['counts'][classification]) in (int, float, bool)


def validate_output(actual, input_data, workdir):
    validate_structure(actual, input_data, workdir)
    names = [module['name'] for module in actual['modules']]
    assert len(names) == len(set(names))
    for module in actual['modules']:
        text(module['name'], nonempty=True); text(module['path'], nonempty=True)
        assert '\\' not in module['path'] and not module['path'].startswith('/')
        for field in ('imports_local', 'imports_stdlib', 'imports_external'): integer(module[field])
    for edge in actual['edges']:
        assert edge['importer'] in names and edge['classification'] in ('local', 'stdlib', 'external')
        integer(edge['line'], 1); text(edge['imported'], nonempty=True); text(edge['alias'], nonempty=True)
    for cycle in actual['cycles']:
        assert cycle
        for name in cycle: text(name, nonempty=True)
    for error in actual['errors']:
        text(error['file'], nonempty=True); text(error['message'], nonempty=True)
    for field in ('files', 'modules', 'edges', 'cyclic_modules'): integer(actual['summary'][field])
    for classification in ('local', 'stdlib', 'external'): integer(actual['summary']['counts'][classification])
