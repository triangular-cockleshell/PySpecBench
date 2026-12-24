from functional_tests.P028._common import json_chain
import json
import pathlib
import copy

import pytest

from functional_tests.shared.jsonutil import json_equal, assert_matches

from functional_tests.shared.case_runner import case_input, load_cases, write_case_files
from functional_tests.P034.checks import output_bytes

_PUBLIC_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "public_cases.json")
_HIDDEN_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")

CASES = _PUBLIC_CASES + _HIDDEN_CASES
PUBLIC = [c["input"] for c in _PUBLIC_CASES if c.get("expect_error") is None]
HIDDEN = [c["input"] for c in _HIDDEN_CASES if c.get("expect_error") is None]
ALL_INPUTS = PUBLIC + HIDDEN
ERROR_CASES = [c for c in CASES if c.get("expect_error")]


def _line_spec():
    return {
        "kind": "line",
        "path": None,
        "delimiter": None,
        "field_index": None,
        "key_type": "string",
    }


def _read_output(path):
    from functional_tests.P034.checks import _output
    return _output({'output_file': path}, pathlib.Path.cwd())[1]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_determinism(independent_solve, case, workdir):
    if case.get("expect_error"):
        with independent_solve(workdir / 'run1') as solve:
            write_case_files(case, workdir / 'run1')
            with pytest.raises(ValueError):
                solve(copy.deepcopy(case_input(case, workdir / "run1")))
    else:
        with independent_solve(workdir / 'run1') as solve:
            write_case_files(case, workdir / 'run1')
            first = solve(copy.deepcopy(case['input']))
        with independent_solve(workdir / 'run2') as solve:
            write_case_files(case, workdir / 'run2')
            second = solve(copy.deepcopy(case['input']))
        assert json_equal(first, second)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_output_json_compatible(solve, case, workdir):
    write_case_files(case)
    if case.get("expect_error"):
        with pytest.raises(ValueError):
            solve(case_input(case, workdir))
        return
    out = solve(case_input(case, workdir))
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_output_schema(solve, case, workdir):
    from functional_tests.P034.contracts import validate_output
    write_case_files(case)
    if case.get("expect_error"):
        with pytest.raises(ValueError): solve(case_input(case, workdir))
        return
    validate_output(solve(case_input(case, workdir)), case["input"], workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case, workdir):
    write_case_files(case)
    with pytest.raises(ValueError):
        solve(case_input(case, workdir))


def test_output_sortedness(solve, workdir):
    data = "cherry\napple\nbanana\ndate\nfig\n"
    pathlib.Path("data.txt").write_text(data, encoding="utf-8")
    out = solve(
        {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": _line_spec(),
            "memory_budget_bytes": 1048576,
            "options": {"on_bad_record": "error"},
        }
    )
    assert json_equal(out['verification'], 'passed')
    lines = _read_output("out.txt")
    assert json_equal(lines, sorted(['cherry', 'apple', 'banana', 'date', 'fig']))


def test_multiset_preserved(solve, workdir):
    records = ["z", "a", "m", "a", "z", "b"] + [f"k{i}" for i in range(50)]
    pathlib.Path("data.txt").write_text("\n".join(records) + "\n", encoding="utf-8")
    out = solve(
        {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": _line_spec(),
            "memory_budget_bytes": 1048576,
            "options": {"on_bad_record": "error"},
        }
    )
    assert json_equal(sorted(_read_output('out.txt')), sorted(records))


def test_stable_mode(solve, workdir):
    lines = ["b|1", "a|2", "b|3", "a|4", "c|5"]
    pathlib.Path("data.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = solve(
        {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": {
                "kind": "line",
                "path": None,
                "delimiter": "|",
                "field_index": 0,
                "key_type": "string",
            },
            "memory_budget_bytes": 1048576,
            "options": {"stable": True, "on_bad_record": "error"},
        }
    )
    sorted_lines = _read_output("out.txt")
    assert sorted_lines.index("b|1") < sorted_lines.index("b|3")
    assert sorted_lines.index("a|2") < sorted_lines.index("a|4")


def test_byte_determinism(independent_solve, workdir):
    data = "\n".join(f"record-{i}" for i in range(100)) + "\n"
    base = {
        "input_file": "data.txt",
        "output_file": "out.txt",
        "key_spec": _line_spec(),
        "memory_budget_bytes": 1048576,
        "options": {"on_bad_record": "error"},
    }
    with independent_solve(workdir / 'run1') as solve:
        (workdir / 'run1' / 'data.txt').write_bytes(data.encode('utf8'))
        solve(copy.deepcopy(base))
        first = output_bytes(workdir / 'run1', "out.txt")
    with independent_solve(workdir / 'run2') as solve:
        (workdir / 'run2' / 'data.txt').write_bytes(data.encode('utf8'))
        solve(copy.deepcopy(base))
        second = output_bytes(workdir / 'run2', "out.txt")
    assert json_equal(first, second)


def test_no_temp_files_left_behind(solve, solve_with_run_observer, workdir):
    from functional_tests.P034.fault_oracle import RunObserver, assert_run_cleanup
    pathlib.Path("data.txt").write_text("c\nb\na\n", encoding="utf-8")
    inp = {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": _line_spec(),
            "memory_budget_bytes": 1048576,
            "options": {"on_bad_record": "error"},
        }
    observer = RunObserver(workdir, inp)
    solve_with_run_observer(inp, observer)
    observer.require_observed()
    assert_run_cleanup(observer, workdir)


def test_reverse_option_ordering(solve, workdir):
    pathlib.Path("data.txt").write_text("b\nc\na\n", encoding="utf-8")
    solve(
        {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": _line_spec(),
            "memory_budget_bytes": 1048576,
            "options": {"reverse": True, "on_bad_record": "error"},
        }
    )
    assert json_equal(_read_output('out.txt'), ['c', 'b', 'a'])


def test_numeric_key_ordering(solve, workdir):
    pathlib.Path("data.txt").write_text('{"n": 10}\n{"n": 9}\n{"n": 2}\n', encoding="utf-8")
    solve(
        {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": {"kind": "json", "path": ["n"], "delimiter": None, "field_index": None, "key_type": "number"},
            "memory_budget_bytes": 1048576,
            "options": {"on_bad_record": "error"},
        }
    )
    assert json_equal(_read_output('out.txt'), ['{"n": 2}', '{"n": 9}', '{"n": 10}'])


def test_case_insensitive_key_ordering(solve, workdir):
    pathlib.Path("data.txt").write_text("banana\nApple\ncherry\n", encoding="utf-8")
    solve(
        {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": _line_spec(),
            "memory_budget_bytes": 1048576,
            "options": {"case_sensitive": False, "on_bad_record": "error"},
        }
    )
    assert json_equal(_read_output('out.txt'), ['Apple', 'banana', 'cherry'])


def test_nested_json_key_ordering(solve, workdir):
    pathlib.Path("data.txt").write_text('{"user": {"name": "zeta"}}\n{"user": {"name": "alpha"}}\n', encoding="utf-8")
    solve(
        {
            "input_file": "data.txt",
            "output_file": "out.txt",
            "key_spec": {"kind": "json", "path": ["user", "name"], "delimiter": None, "field_index": None, "key_type": "string"},
            "memory_budget_bytes": 1048576,
            "options": {"on_bad_record": "error"},
        }
    )
    assert json_equal(_read_output('out.txt'), ['{"user": {"name": "alpha"}}', '{"user": {"name": "zeta"}}'])


def _sort_input(spec=None, **options):
    return {'input_file': 'data.txt', 'output_file': './out.txt', 'key_spec': spec or _line_spec(),
            'memory_budget_bytes': 1048576, 'options': {'on_bad_record': 'error', **options}}


@pytest.mark.parametrize('requirement', ['FR-06', 'FR-10'], ids=lambda value: value)
def test_raw_record_dedup_preserves_whitespace_distinct_json(solve, workdir, requirement):
    from functional_tests.P034.checks import exact_dedup, file_stats
    pathlib.Path('data.txt').write_bytes(b'{"k":"a", "v":1}\n{"k":"a","v":1}\n{"k":"a", "v":1}\n{"k":"a","v":2}\n')
    inp = _sort_input({'kind': 'json', 'path': ['k'], 'key_type': 'string'}, stable=True, dedup='exact'); out = solve(inp)
    if requirement is None or requirement == 'FR-06':
        exact_dedup(out, inp, workdir, {})
    if requirement is None or requirement == 'FR-10':
        file_stats(out, inp, workdir, {})
        assert json_equal(out['stats']['records_read'], 4) and json_equal(out['stats']['records_written'], 3) and json_equal(out['stats']['records_skipped'], 0)


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-05'], ids=lambda value: value)
def test_unicode_casefold_equal_keys_are_stable(solve, workdir, requirement):
    pathlib.Path('data.txt').write_text('Straße|first\nSTRASSE|second\nb|third\n', encoding='utf8')
    inp = _sort_input({'kind': 'line', 'delimiter': '|', 'field_index': 0, 'key_type': 'string'}, stable=True, case_sensitive=False)
    solve(inp); rows = _read_output('./out.txt')
    if requirement is None or requirement == 'FR-02':
        assert json_equal([row.split('|')[0].casefold() for row in rows], ['b', 'strasse', 'strasse'])
    if requirement is None or requirement == 'FR-05':
        assert json_equal([row for row in rows if json_equal(row.split('|')[0].casefold(), 'strasse')], ['Straße|first', 'STRASSE|second'])

@pytest.mark.parametrize('bad', [b'bad\n', b'\xff\n', b'{"other":1}\n', b'{"n":"not-number"}\n', b'\n', b'\r\n'])
def test_bad_utf8_json_missing_and_numeric_keys_error_or_skip(solve, workdir, bad):
    from functional_tests.P034.checks import file_sort
    raw = b'{"n":2}\n' + bad + b'{"n":1}\n'
    pathlib.Path('data.txt').write_bytes(raw)
    inp = _sort_input({'kind': 'json', 'path': ['n'], 'key_type': 'number'})
    with pytest.raises(ValueError): solve(inp)
    pathlib.Path('data.txt').write_bytes(raw)
    skipped = {**inp, 'options': {'on_bad_record': 'skip'}}
    out = solve(skipped); file_sort(out, skipped, workdir, {})
    assert json_equal(out['stats']['records_read'], 3) and json_equal(out['stats']['records_skipped'], 1)
    assert json_equal(_read_output('./out.txt'), ['{"n":1}', '{"n":2}'])


def test_oversized_record_policy_is_error_or_counted_skip(solve, workdir):
    raw = b'z' * (8 * 1048576) + b'\na\n'
    pathlib.Path('data.txt').write_bytes(raw)
    rejected = False
    try:
        first = solve(_sort_input())
    except ValueError as error:
        # The tolerance is implementation-documented, not fixed by this task.
        # Do not assume 8 MiB exceeds every legal retained-record allowance.
        reason = str(error).casefold()
        assert any(word in reason for word in ('record', 'size', 'length', 'large', 'memory', 'budget', 'exceed',
                                               '记录', '过大', '大小', '长度', '内存', '预算')), \
            'The otherwise valid long-record fixture needs an identifiable record/size/memory rejection'
        rejected = True
    else:
        assert json_equal(_read_output('./out.txt'), ['a', 'z' * (8 * 1048576)])
        assert json_equal(first['stats']['records_read'], 2)
        assert json_equal(first['stats']['records_skipped'], 0)
        assert json_equal(first['stats']['records_written'], 2)
    # The second policy starts without an output from the first successful call.
    # The task does not prescribe overwriting a pre-existing destination.
    pathlib.Path('out.txt').unlink(missing_ok=True)
    pathlib.Path('data.txt').write_bytes(raw)
    out = solve(_sort_input(on_bad_record='skip'))
    expected = ['a'] if rejected else ['a', 'z' * (8 * 1048576)]
    assert json_equal(_read_output('./out.txt'), expected)
    assert json_equal(out['stats']['records_read'], 2)
    assert json_equal(out['stats']['records_skipped'], int(rejected))
    assert json_equal(out['stats']['records_written'], len(expected))


@pytest.mark.parametrize('requirement', ['FR-04', 'FR-09', 'FR-10'], ids=lambda value: value)
def test_small_multi_run_merge_reads_actual_output_and_cleans_temps(solve, solve_with_run_observer, workdir, requirement):
    count = 384 if requirement in (None, 'FR-04') else 8
    rows = [f'{i:04d}|' + 'x' * 8192 for i in range(count - 1, -1, -1)]
    pathlib.Path('data.txt').write_text('\n'.join(rows) + '\n', encoding='utf8')
    inp = _sort_input(stable=True, chunk_checksums=True)
    if requirement is None or requirement in ('FR-04', 'FR-09'):
        from functional_tests.P034.fault_oracle import RunObserver
        observer = RunObserver(workdir, inp)
        out = solve_with_run_observer(inp, observer)
        observer.require_observed()
        if requirement is None or requirement == 'FR-04':
            assert json_equal(_read_output('./out.txt'), sorted(rows))
    else:
        out = solve(inp)
    if requirement is None or requirement == 'FR-09':
        assert json_equal(_read_output('./out.txt'), sorted(rows))
        assert json_equal(out['verification'], 'passed')
        from functional_tests.P034.fault_oracle import assert_run_cleanup
        assert_run_cleanup(observer, workdir)
    if requirement is None or requirement == 'FR-10':
        assert json_chain(out['stats']['records_read'], out['stats']['records_written'], count)
        assert json_equal(out['stats']['records_skipped'], 0)
        assert json_equal(out['stats']['bytes_written'], len(output_bytes(workdir, './out.txt')))


@pytest.mark.parametrize('compression', ['none', 'zstd'])
@pytest.mark.parametrize('checksums', [True, False])
def test_run_observer_noop_matches_main_solve(solve, solve_with_run_observer, workdir, compression, checksums):
    from functional_tests.P034.fault_oracle import RunObserver, assert_run_cleanup
    rows = ['c|three', 'a|one', 'b|two', 'a|four']
    pathlib.Path('data.txt').write_bytes(('\n'.join(rows) + '\n').encode('utf8'))
    inp = _sort_input(stable=True, compression=compression, chunk_checksums=checksums)
    baseline = solve(inp)
    baseline_bytes = output_bytes(workdir, './out.txt')
    pathlib.Path('out.txt').unlink()
    pathlib.Path('data.txt').write_bytes(('\n'.join(rows) + '\n').encode('utf8'))
    observer = RunObserver(workdir, inp)
    observed = solve_with_run_observer(inp, observer)
    observer.require_observed()
    assert json_equal(observed, baseline), 'No-op auxiliary observer changed the JSON result'
    assert output_bytes(workdir, './out.txt') == baseline_bytes, 'No-op auxiliary observer changed output bytes'
    assert_run_cleanup(observer, workdir)


@pytest.mark.parametrize('compression', ['none', 'zstd'])
@pytest.mark.parametrize('policy', ['error', 'skip'])
@pytest.mark.parametrize('location', ['first', 'middle'])
def test_actual_closed_run_corruption_is_checksum_failure(solve, solve_with_run_observer, workdir, compression, policy, location):
    from functional_tests.P034.fault_oracle import RunObserver, checksum_failure
    pathlib.Path('data.txt').write_bytes(b'c|three\na|one\nb|two\na|four\n')
    inp = _sort_input(stable=True, compression=compression, chunk_checksums=True, on_bad_record=policy)
    observer = RunObserver(workdir, inp, mutate=True, location=location)
    checksum_failure(lambda: solve_with_run_observer(inp, observer), observer, workdir)


@pytest.mark.parametrize('compression', ['none', 'zstd'])
def test_disabled_checksums_do_not_mislabel_real_run_corruption(solve, solve_with_run_observer, workdir, compression):
    from functional_tests.P034.fault_oracle import RunObserver, assert_run_cleanup
    pathlib.Path('data.txt').write_bytes(b'c\na\nb\n')
    inp = _sort_input(compression=compression, chunk_checksums=False)
    observer = RunObserver(workdir, inp, mutate=True, location='first')
    failed = False
    try:
        solve_with_run_observer(inp, observer)
    except ValueError as error:
        failed = True
        assert 'checksum mismatch' not in str(error).casefold(), 'Disabled checksums must not report a checksum mismatch'
    observer.require_observed()
    assert_run_cleanup(observer, workdir, failed=failed)


def test_observer_empty_input_emits_no_runs(solve, solve_with_run_observer, workdir):
    from functional_tests.P034.fault_oracle import RunObserver, assert_run_cleanup
    pathlib.Path('data.txt').write_bytes(b'')
    inp = _sort_input(chunk_checksums=True)
    observer = RunObserver(workdir, inp)
    out = solve_with_run_observer(inp, observer)
    observer.require_observed(minimum=0)
    assert not observer.events and not observer.mutations, 'Empty input must have no initial-run callback'
    assert output_bytes(workdir, './out.txt') == b'' and out['verification'] == 'passed'
    assert_run_cleanup(observer, workdir)


def test_observer_reports_all_real_initial_runs(solve, solve_with_run_observer, workdir):
    from functional_tests.P034.fault_oracle import RunObserver, assert_run_cleanup
    rows = [f'{i:04d}|' + 'x' * 8192 for i in range(383, -1, -1)]
    pathlib.Path('data.txt').write_bytes(('\n'.join(rows) + '\n').encode('utf8'))
    inp = _sort_input(stable=True, chunk_checksums=True, compression='none')
    observer = RunObserver(workdir, inp)
    solve_with_run_observer(inp, observer)
    observer.require_observed()
    assert output_bytes(workdir, './out.txt') == ('\n'.join(sorted(rows)) + '\n').encode('utf8')
    assert_run_cleanup(observer, workdir)


def test_reported_runs_include_observed_initial_runs(solve, solve_with_run_observer, workdir):
    """FR-10: count independently observed initial runs without prescribing a strategy."""
    from functional_tests.P034.fault_oracle import RunObserver, assert_reported_runs_include_observations
    rows = [f'{i:04d}|' + 'x' * 8192 for i in range(383, -1, -1)]
    pathlib.Path('data.txt').write_bytes(('\n'.join(rows) + '\n').encode('utf8'))
    inp = _sort_input(stable=True, chunk_checksums=True, compression='none')
    observer = RunObserver(workdir, inp)
    out = solve_with_run_observer(inp, observer)
    observer.require_observed()
    assert_reported_runs_include_observations(out, observer)


RECORD_BOUNDARIES = [
    (b'', []), (b'\n', ['']), (b'\n\n', ['', '']),
    (b'b\r\na\r\n', ['b', 'a']), (b'b\na', ['b', 'a']),
    (b'b\na\r', ['b', 'a\r']), (b'\n b \r\n\n', ['', ' b ', '']),
    ('z\u2028a\nb\n'.encode('utf8'), ['z\u2028a', 'b']),
    ('z\u0085a\nb\n'.encode('utf8'), ['z\u0085a', 'b']),
    ('z\u2029a\nb\n'.encode('utf8'), ['z\u2029a', 'b']),
]


@pytest.mark.parametrize('raw,records', RECORD_BOUNDARIES)
def test_lf_crlf_empty_and_unicode_record_boundaries(solve, workdir, raw, records):
    from functional_tests.P034.checks import file_sort
    pathlib.Path('data.txt').write_bytes(raw)
    inp = _sort_input(stable=True); out = solve(inp)
    wanted = b''.join(record.encode('utf8') + b'\n' for record in sorted(records))
    assert output_bytes(workdir, './out.txt') == wanted
    file_sort(out, inp, workdir, {})
