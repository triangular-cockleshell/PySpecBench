"""Read the produced file; solver-reported sortedness alone is not an oracle."""
from functional_tests.shared.jsonutil import json_equal
import json
from pathlib import Path
from functional_tests.shared.case_runner import subject_path
from functional_tests.P034.reference import original_input


def record_bytes(raw, *, input_records=True):
    """LF framing; CRLF is normalized only on terminated input records."""
    if not raw: return []
    lines = raw.split(b'\n')
    terminated = len(lines) - 1
    if raw.endswith(b'\n'): lines.pop()
    if input_records:
        lines = [line[:-1] if index < terminated and line.endswith(b'\r') else line
                 for index, line in enumerate(lines)]
    return lines


def _key(record, spec, options):
    if spec['kind'] == 'line':
        value = record if spec.get('delimiter') is None else record.split(spec['delimiter'])[spec['field_index']]
    else:
        value = json.loads(record)
        for field in spec['path']: value = value[field]
    if spec.get('key_type', 'string') == 'number':
        from decimal import Decimal, InvalidOperation
        if type(value) is bool: raise ValueError('bool numeric key')
        try:
            value = Decimal(str(value))
        except InvalidOperation as error:
            raise ValueError('invalid numeric key') from error
        if not value.is_finite(): raise ValueError('nonfinite')
    elif type(value) is not str: raise ValueError('string key')
    if type(value) is str and not options.get('case_sensitive', True): value = value.casefold()
    return value


def file_sort(actual, input_data, workdir, args):
    reference, raw = original_input(input_data, workdir)
    options = reference.get('options', {})
    _, accepted, skipped = _accepted(input_data, workdir)
    ordered = sorted(accepted, key=lambda row: row[1], reverse=options.get('reverse', False))
    if options.get('dedup', 'none') == 'exact':
        seen = set(); unique = []
        for row in ordered:
            if row[0] not in seen: unique.append(row); seen.add(row[0])
        ordered = unique
    observed, got = _output(input_data, workdir)
    if options.get('stable', False) or len({row[1] for row in ordered}) == len(ordered):
        assert json_equal(got, [row[0] for row in ordered])
    else:
        assert json_equal(sorted(got), sorted((row[0] for row in ordered)))
        try:
            keys = [_key(row, reference['key_spec'], options) for row in got]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise AssertionError('Output artifact contains a malformed record/key') from error
        assert json_equal(keys, sorted(keys, reverse=options.get('reverse', False)))
    assert json_equal(actual['stats']['records_read'], len(record_bytes(raw)))
    assert json_equal(actual['stats']['records_skipped'], skipped)
    assert json_equal(actual['stats']['records_written'], len(got))
    assert json_equal(actual['stats']['bytes_written'], len(observed))


def _accepted(input_data, workdir):
    reference, raw = original_input(input_data, workdir)
    options = reference.get('options', {}); accepted = []; skipped = 0
    for index, line in enumerate(record_bytes(raw)):
        try:
            record = line.decode('utf8'); key = _key(record, reference['key_spec'], options)
        except (ValueError, KeyError, IndexError, TypeError):
            assert json_equal(options.get('on_bad_record', 'error'), 'skip'); skipped += 1; continue
        accepted.append((record, key, index))
    return raw, accepted, skipped


def output_bytes(workdir, name):
    """Read subject-produced bytes only after refusing reparse-point traversal."""
    try:
        target = subject_path(workdir, name)
        return target.read_bytes()
    except OSError as error:
        raise AssertionError(f'Output artifact cannot be read: {name}: {error}') from error


def _output(input_data, workdir):
    raw = output_bytes(workdir, input_data['output_file'])
    try:
        assert not raw or raw.endswith(b'\n'), 'Nonempty output must terminate every record with LF'
        return raw, [line.decode('utf8') for line in record_bytes(raw, input_records=False)]
    except UnicodeDecodeError as error:
        raise AssertionError('Output artifact is not UTF-8') from error


def record_multiset(actual, input_data, workdir, args):
    _, accepted, _ = _accepted(input_data, workdir); _, got = _output(input_data, workdir)
    expected = [row[0] for row in accepted]
    if input_data.get('options', {}).get('dedup', 'none') == 'exact': expected = list(set(expected))
    assert json_equal(sorted(got), sorted(expected))


def sort_order(actual, input_data, workdir, args):
    _, got = _output(input_data, workdir); options = input_data.get('options', {})
    try:
        values = [_key(row, input_data['key_spec'], options) for row in got]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise AssertionError('Output artifact contains a malformed record/key') from error
    assert json_equal(values, sorted(values, reverse=options.get('reverse', False)))


def stable_order(actual, input_data, workdir, args):
    assert input_data.get('options', {}).get('stable', False)
    _, accepted, _ = _accepted(input_data, workdir)
    expected = sorted(accepted, key=lambda row: row[1], reverse=input_data.get('options', {}).get('reverse', False))
    records = [row[0] for row in expected]
    if input_data.get('options', {}).get('dedup', 'none') == 'exact': records = list(dict.fromkeys(records))
    assert json_equal(_output(input_data, workdir)[1], records)


def exact_dedup(actual, input_data, workdir, args):
    assert json_equal(input_data.get('options', {}).get('dedup'), 'exact')
    _, accepted, _ = _accepted(input_data, workdir); _, got = _output(input_data, workdir)
    assert json_equal(len(got), len(set(got)))
    assert json_equal(set(got), {row[0] for row in accepted})


def file_stats(actual, input_data, workdir, args):
    raw, _, skipped = _accepted(input_data, workdir); observed, got = _output(input_data, workdir)
    assert json_equal(actual['stats']['records_read'], len(record_bytes(raw)))
    assert json_equal(actual['stats']['records_skipped'], skipped)
    assert json_equal(actual['stats']['records_written'], len(got))
    assert json_equal(actual['stats']['bytes_written'], len(observed))


def output_file_format(actual, input_data, workdir, args):
    assert json_equal(actual['output_file'], input_data['output_file']) and json_equal(actual['verification'], 'passed')
    _, got = _output(input_data, workdir)
    if input_data['key_spec']['kind'] == 'json':
        for record in got:
            try: parsed = json.loads(record)
            except (ValueError, TypeError) as error:
                raise AssertionError('Output artifact contains invalid JSON') from error
            assert type(parsed) is dict
