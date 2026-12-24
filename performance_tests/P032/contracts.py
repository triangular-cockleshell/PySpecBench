from functional_tests.P028._common import integer, json_value, keys, text


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('modules', 'edges', 'cycles', 'errors', 'summary'))
    for field in ('modules', 'edges', 'cycles', 'errors'): assert type(actual[field]) is list
    names = []
    for module in actual['modules']:
        keys(module, ('name', 'path', 'is_package', 'imports_local', 'imports_stdlib', 'imports_external', 'has_errors'))
        names.append(module['name']); text(module['name'], nonempty=True); text(module['path'], nonempty=True)
        assert type(module['is_package']) is bool and type(module['has_errors']) is bool
        assert '\\' not in module['path'] and not module['path'].startswith('/')
        for field in ('imports_local', 'imports_stdlib', 'imports_external'): integer(module[field])
    assert len(names) == len(set(names))
    for edge in actual['edges']:
        keys(edge, ('importer', 'imported', 'line', 'alias', 'classification'))
        assert edge['importer'] in names and edge['classification'] in ('local', 'stdlib', 'external')
        integer(edge['line'], 1); text(edge['imported'], nonempty=True); text(edge['alias'], nonempty=True)
    assert type(actual['cycles']) is list
    for cycle in actual['cycles']:
        assert type(cycle) is list and cycle
        for name in cycle: text(name, nonempty=True)
    for error in actual['errors']: keys(error, ('file', 'message')); text(error['message'], nonempty=True)
    keys(actual['summary'], ('files', 'modules', 'edges', 'cyclic_modules', 'counts'))
    keys(actual['summary']['counts'], ('local', 'stdlib', 'external'))
    for field in ('files', 'modules', 'edges', 'cyclic_modules'): integer(actual['summary'][field])
    for classification in ('local', 'stdlib', 'external'): integer(actual['summary']['counts'][classification])
