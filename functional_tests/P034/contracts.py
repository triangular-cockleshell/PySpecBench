import codecs
import stat
from functional_tests.shared.case_runner import subject_path
from functional_tests.shared.client import HarnessError
from functional_tests.P028._common import integer, json_value, keys


def validate_report_structure(actual, input_data):
    json_value(actual); keys(actual, ('output_file', 'verification', 'stats'))
    assert actual['output_file'] == input_data['output_file']
    assert actual['verification'] in ('passed', 'failed')
    keys(actual['stats'], ('records_read', 'records_written', 'records_skipped', 'runs_created', 'merge_passes', 'bytes_written'))
    for name in ('records_read', 'records_written', 'records_skipped', 'runs_created', 'merge_passes', 'bytes_written'): integer(actual['stats'][name])


def output_file_statistics(workdir, name, *, chunk_bytes=65536):
    """Inspect the complete artifact using bounded buffers, even at 5 GB.

    Count only LF record framing, and validate UTF-8 incrementally across
    block boundaries. No full-file read, split, or list of records is retained.
    """
    assert type(chunk_bytes) is int and chunk_bytes > 0
    target = subject_path(workdir, name)
    total = records = 0
    last = None
    decoder = codecs.getincrementaldecoder('utf-8')('strict')
    try:
        assert stat.S_ISREG(target.stat().st_mode), 'Required sorted output is not a regular file'
        with target.open('rb') as stream:
            while chunk := stream.read(chunk_bytes):
                total += len(chunk)
                records += chunk.count(b'\n')
                last = chunk[-1]
                decoder.decode(chunk, final=False)
            decoder.decode(b'', final=True)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError) as error:
        raise AssertionError('Required sorted output is missing or not a file') from error
    except UnicodeDecodeError as error:
        raise AssertionError('Output artifact is not UTF-8') from error
    except OSError as error:
        raise HarnessError('Sorted output observation failed: ' + str(error)) from error
    assert total == 0 or last == 10, 'Nonempty output must terminate every record with LF'
    return {'bytes_written': total, 'records_written': records}


def validate_output(actual, input_data, workdir, *, physical=True):
    validate_report_structure(actual, input_data)
    if physical:
        observed = output_file_statistics(workdir, input_data['output_file'])
        assert actual['stats']['bytes_written'] == observed['bytes_written']
        assert actual['stats']['records_written'] == observed['records_written']
