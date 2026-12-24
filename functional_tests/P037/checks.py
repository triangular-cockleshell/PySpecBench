"""Independent final-state statistics when stats is the last operation."""
from functional_tests.shared.jsonutil import json_equal, assert_matches
from datetime import datetime


def seconds(value):
    return value if type(value) is int else int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())


def final_stats(actual, input_data, workdir, args):
    operation = input_data['operations'][-1]
    assert json_equal(operation['op'], 'stats')
    records = actual['state']['keys']
    supplied = operation.get('timestamp')
    at = seconds(supplied) if supplied is not None else max((seconds(r['started_at']) for r in records.values()), default=0)
    expected = {'in_progress': 0, 'completed': 0, 'expired': 0, 'total': len(records)}
    for record in records.values():
        category = 'expired' if at > seconds(record['started_at']) + record['ttl_seconds'] else record['status']
        expected[category] += 1
    assert_matches(actual['results'][-1]['stats'], expected)
