import yaml
from functional_tests.P028._common import integer, json_value, keys, text

COUNTERS = ('processed', 'succeeded', 'failed', 'dropped', 'deduped', 'superseded', 'quarantined', 'attempts', 'retried', 'aggregates_computed')


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('output_records', 'quarantined', 'metrics', 'checkpoint', 'aggregates', 'progress'))
    assert type(actual['output_records']) is list and type(actual['quarantined']) is list and type(actual['aggregates']) is dict
    for record in actual['output_records']:
        assert type(record) is dict
        for value in record.values(): assert value is None or type(value) in (str, int, float)
    for record in actual['aggregates'].values(): assert type(record) is dict
    text(actual['checkpoint'], nonempty=True)
    config = input_data['config']
    if type(config) is str: config = yaml.safe_load(config)
    keys(actual['metrics'], ('per_stage', 'totals'))
    assert type(actual['metrics']['per_stage']) is dict
    assert set(actual['metrics']['per_stage']) == {s['name'] for s in config['stages']}
    for stage in actual['metrics']['per_stage'].values():
        keys(stage, COUNTERS)
        for counter in COUNTERS: integer(stage[counter])
    keys(actual['metrics']['totals'], COUNTERS)
    for counter in COUNTERS: integer(actual['metrics']['totals'][counter])
    for entry in actual['quarantined']:
        keys(entry, ('record_index', 'derived_identity', 'stage', 'error')); text(entry['error'], nonempty=True)
        if entry['record_index'] is None:
            keys(entry['derived_identity'], ('aggregate_stage', 'group_values', 'revision')); integer(entry['derived_identity']['revision'], 1)
        else: integer(entry['record_index']); assert entry['derived_identity'] is None
    keys(actual['progress'], ('completed_chunks', 'total_chunks', 'all_records_attempted', 'quarantined_records', 'complete'))
    for field in ('completed_chunks', 'total_chunks', 'quarantined_records'): integer(actual['progress'][field])
    for field in ('all_records_attempted', 'complete'): assert type(actual['progress'][field]) is bool
