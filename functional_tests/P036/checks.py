"""Counters are checked separately from pipeline transformation correctness."""
from functional_tests.shared.jsonutil import json_equal
from functional_tests.P036.contracts import COUNTERS

PROGRESS_FIELDS = ('completed_chunks', 'total_chunks', 'all_records_attempted', 'quarantined_records', 'complete')


def progress_projection(progress):
    """Compare the documented progress fields without closing report metadata."""
    return {field: progress[field] for field in PROGRESS_FIELDS}


def metric_accounting(actual, input_data, workdir, args):
    for stage in actual['metrics']['per_stage'].values():
        assert json_equal(stage['processed'], sum((stage[k] for k in ('succeeded', 'failed', 'dropped', 'deduped', 'superseded'))))
        assert stage['quarantined'] <= stage['failed']
        assert json_equal(stage['attempts'], stage['processed'] + stage['retried'])
    for field in COUNTERS:
        assert json_equal(actual['metrics']['totals'][field], sum((stage[field] for stage in actual['metrics']['per_stage'].values())))


def progress_accounting(actual, input_data, workdir, args):
    config = input_data['config']
    if type(config) is str:
        import yaml
        config = yaml.safe_load(config)
    total = (len(input_data['records']) + config['chunk_size'] - 1) // config['chunk_size']
    progress = actual['progress']
    assert json_equal(progress['total_chunks'], total)
    assert progress['completed_chunks'] <= total
    assert json_equal(progress['quarantined_records'], len(actual['quarantined']))
    if progress['complete']:
        assert progress['all_records_attempted'] and not actual['quarantined']
