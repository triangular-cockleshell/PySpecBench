import json
import pathlib

import pytest

from functional_tests.shared.jsonutil import json_equal, assert_matches

from functional_tests.shared.case_runner import load_cases, write_case_files
from functional_tests.shared.records import RequirementNotObserved, note_failure


def _observe(requirement, name, assertion):
    """Keep unavailable subject fields separate from direct assertion failures."""
    try:
        assertion()
    except RequirementNotObserved as error:
        note_failure(f'{requirement}: {name}', str(error))

_PUBLIC_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "public_cases.json")
_HIDDEN_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")

CASES = _PUBLIC_CASES + _HIDDEN_CASES
PUBLIC = [c["input"] for c in _PUBLIC_CASES if c.get("expect_error") is None]
HIDDEN = [c["input"] for c in _HIDDEN_CASES if c.get("expect_error") is None]
ALL_INPUTS = PUBLIC + HIDDEN
ERROR_CASES = [c for c in CASES if c.get("expect_error")]


def _seed_tree(base, n=500):
    files = {}
    for i in range(n):
        files[f"{base}/mod{i}.py"] = "import json\nimport os\n"
    return files


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_determinism(solve, case, workdir):
    write_case_files(case)
    if case.get("expect_error"):
        with pytest.raises(ValueError):
            solve(case["input"])
    else:
        assert json_equal(solve(case['input']), solve(case['input']))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_output_json_compatible(solve, case, workdir):
    write_case_files(case)
    if case.get("expect_error"):
        with pytest.raises(ValueError):
            solve(case["input"])
        return
    out = solve(case["input"])
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_output_schema(solve, case, workdir):
    from functional_tests.P032.contracts import validate_output
    write_case_files(case)
    if case.get("expect_error"):
        with pytest.raises(ValueError): solve(case["input"])
        return
    validate_output(solve(case["input"]), case["input"], workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case, workdir):
    write_case_files(case)
    with pytest.raises(ValueError):
        solve(case["input"])


def test_scan_twice_identical(solve, workdir):
    inp = {
        "root": "pkg",
        "options": {"include_tests": True},
    }
    pathlib.Path("pkg").mkdir(exist_ok=True)
    (pathlib.Path("pkg") / "a.py").write_text("import os\n", encoding="utf-8")
    first = solve(inp)
    second = solve(inp)
    assert json_equal(first, second)


def test_edge_endpoints_in_module_list(independent_solve, workdir):
    from functional_tests.P032.checks import graph_classifications
    for index, case in enumerate(CASES):
        if case.get("expect_error"):
            continue
        isolated = workdir / str(index)
        with independent_solve(isolated) as solve:
            write_case_files(case)
            out = solve(case["input"])
        # The fixture universe is independent of a submitted module list. A
        # discovery omission belongs to FR-01, not automatically to FR-06.
        module_names = [m['name'] for m in case['expected']['modules']]
        _observe('FR-06', 'classification_' + case['name'], lambda:
                 graph_classifications(out, case['input'], isolated,
                                       {'module_names': module_names, 'expected_edges': case['expected']['edges']}))


def test_per_module_counts_sum_to_edges(solve, workdir):
    inp = {
        "root": "proj",
        "options": {"include_tests": True},
    }
    pathlib.Path("proj").mkdir(exist_ok=True)
    (pathlib.Path("proj") / "__init__.py").write_text("", encoding="utf-8")
    (pathlib.Path("proj") / "a.py").write_text("import os\nimport json\nimport proj.a\n", encoding="utf-8")
    out = solve(inp)
    # FR-09 owns the summary, so use the fixture's three import statements.
    # A per-file counter defect is checked by FR-08, not propagated here.
    assert json_equal(out['summary']['edges'], 3)
    assert json_equal(out['summary']['counts'], {'local': 1, 'stdlib': 2, 'external': 0})


def test_cycles_only_local(solve, workdir):
    inp = {
        "root": "pkg",
        "options": {"include_tests": True},
    }
    pathlib.Path("pkg").mkdir(exist_ok=True)
    (pathlib.Path("pkg") / "__init__.py").write_text("", encoding="utf-8")
    (pathlib.Path("pkg") / "x.py").write_text("import pkg.y\nimport os\n", encoding="utf-8")
    (pathlib.Path("pkg") / "y.py").write_text("import pkg.x\n", encoding="utf-8")
    out = solve(inp)
    assert json_equal(out['cycles'], [['pkg.x', 'pkg.y']])


def _tree(files):
    for path, source in files.items():
        target = pathlib.Path(path); target.parent.mkdir(parents=True, exist_ok=True); target.write_text(source, encoding='utf8')


@pytest.mark.parametrize('requirement', ['FR-01', 'FR-03', 'FR-05', 'FR-06', 'FR-09', 'FR-10'], ids=lambda value: value)
def test_namespace_from_target_aliases_and_local_stdlib_shadow(solve, workdir, requirement):
    _tree({'scan/main.py': 'import json as j\nfrom ns import util as u, missing\nfrom ns import *\nimport external_lib\n',
           'scan/json.py': '', 'scan/ns/util.py': ''})
    out = solve({'root': 'scan'}); edges = out['edges']
    if requirement is None or requirement == 'FR-01':
        assert json_equal({m['name'] for m in out['modules']}, {'json', 'main', 'ns.util'})
        assert all(m['is_package'] is False for m in out['modules'])
    if requirement is None or requirement == 'FR-03':
        from collections import Counter
        assert json_equal(Counter(e['importer'] for e in edges), Counter({'main': 5}))
    if requirement is None or requirement == 'FR-05':
        assert json_equal(sorted(((e['importer'], e['imported'], e['alias'], e['line']) for e in edges)), [('main', 'external_lib', 'external_lib', 4), ('main', 'json', 'j', 1), ('main', 'ns', '*', 3), ('main', 'ns', 'missing', 2), ('main', 'ns.util', 'u', 2)])
    if requirement is None or requirement == 'FR-06':
        from functional_tests.P032.checks import graph_classifications
        _observe('FR-06', 'namespace_classification', lambda:
                 graph_classifications(out, {'root': 'scan'}, workdir,
                                       {'module_names': ['json', 'main', 'ns.util'], 'expected_import_counts': {'main': 5}}))
    if requirement is None or requirement == 'FR-09':
        assert json_equal(out['summary']['counts'], {'local': 4, 'stdlib': 0, 'external': 1})
        assert json_equal(out['summary']['modules'], 3) and json_equal(out['summary']['edges'], 5)
    if requirement is None or requirement == 'FR-10':
        assert json_equal([m['name'] for m in out['modules']], sorted((m['name'] for m in out['modules'])))
        order = [(e['importer'], e['imported'], e['line']) for e in edges]
        assert json_equal(order, sorted(order))


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-04', 'FR-10'], ids=lambda value: value)
def test_per_file_resolution_and_syntax_errors_preserve_other_statements(solve, workdir, requirement):
    _tree({'pkg/__init__.py': '', 'pkg/a.py': 'from ... import x\nimport os\n', 'pkg/b.py': 'import (\n', 'pkg/c.py': 'import json\n'})
    out = solve({'root': 'pkg'})
    if requirement is None or requirement == 'FR-02':
        assert any((json_equal(e['file'], 'pkg/b.py') and e['message'].strip() for e in out['errors']))
        from functional_tests.P032.checks import per_file_report
        _observe('FR-02', 'syntax_file_error_flag', lambda:
                 per_file_report(out, {}, workdir, {'modules': [{'name': 'pkg.b', 'has_errors': True}]}))
        assert any((json_equal(e['importer'], 'pkg.c') and json_equal(e['imported'], 'json') for e in out['edges']))
    if requirement is None or requirement == 'FR-04':
        assert any((json_equal(e['file'], 'pkg/a.py') and e['message'].strip() for e in out['errors']))
        assert json_equal([(e['imported'], e['line']) for e in out['edges'] if json_equal(e['importer'], 'pkg.a')], [('os', 2)])
        from functional_tests.P032.checks import per_file_report
        _observe('FR-04', 'relative_file_error_flag', lambda:
                 per_file_report(out, {}, workdir, {'modules': [{'name': 'pkg.a', 'has_errors': True}]}))
    if requirement is None or requirement == 'FR-10':
        order = [(e['importer'], e['imported'], e['line']) for e in out['edges']]
        assert json_equal(order, sorted(order))
        assert json_equal([m['name'] for m in out['modules']], sorted((m['name'] for m in out['modules'])))


def test_report_paths_absolute_and_lexically_normalized_relative(solve, workdir, independent_solve):
    from functional_tests.P032.checks import per_file_report
    with independent_solve(workdir / 'scan') as scan_solve:
        _tree({'a.py': 'import os\n'})
        dot = scan_solve({'root': '.'})
    relative = solve({'root': 'scan/../scan/./'})
    absolute = solve({'root': str(workdir / 'scan')})
    # These are different inputs. Additional allowed metadata may preserve the
    # requested root; only the documented normalized report paths must agree.
    for out in (relative, absolute):
        _observe('FR-08', 'normalized_report_path', lambda:
                 per_file_report(out, {}, workdir, {'modules': [{'name': 'a', 'path': 'scan/a.py'}]}))
    _observe('FR-08', 'dot_report_path', lambda:
             per_file_report(dot, {}, workdir / 'scan', {'modules': [{'name': 'a', 'path': './a.py'}]}))


def test_name_collision_is_global_before_syntax_parsing(solve, workdir):
    _tree({'scan/a.py': 'import (\n', 'scan/a/__init__.py': ''})
    with pytest.raises(ValueError): solve({'root': 'scan'})


def test_scan_never_executes_source_and_reports_self_cycle(solve, workdir):
    _tree({'scan/a.py': "from pathlib import Path\nPath('executed.txt').write_text('bad')\nimport a\n"})
    out = solve({'root': 'scan'})
    assert not pathlib.Path('executed.txt').exists()
    assert json_equal(out['cycles'], [['a']]) and json_equal(out['summary']['cyclic_modules'], 1)


@pytest.mark.parametrize('requirement', ['FR-01', 'FR-10'], ids=lambda value: value)
def test_terminal_init_only_is_stripped_and_source_records_are_sorted(solve, workdir, requirement):
    _tree({'proj/__init__.py': '', 'proj/__init__/x.py': '', 'proj/z.py': '', 'proj/a.py': ''})
    out = solve({'root': 'proj'})
    if requirement is None or requirement == 'FR-01':
        assert json_equal({m['name']: m['is_package'] for m in out['modules']}, {'proj': True, 'proj.__init__.x': False, 'proj.a': False, 'proj.z': False})
    if requirement is None or requirement == 'FR-10':
        assert json_equal([m['name'] for m in out['modules']], sorted((m['name'] for m in out['modules'])))
