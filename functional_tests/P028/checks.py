"""Independent, deliberately small interval reference used by functional vectors."""
from functional_tests.shared.jsonutil import json_equal, assert_matches
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN


def instant(value):
    if type(value) is int: return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=value)
    if type(value) is not str: raise ValueError('timestamp')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def stamp(value):
    return value.isoformat(timespec='microseconds').replace('+00:00', 'Z')


def rounded(value):
    return float(Decimal(value).quantize(Decimal('0.000001'), rounding=ROUND_HALF_EVEN))


def reference(input_data):
    records = [dict(row, start=instant(row['start']), end=instant(row['end'])) for row in input_data['dataset']]
    if input_data.get('options', {}).get('merge_overlaps', False):
        merged = []
        for series in sorted({r['series'] for r in records}):
            component = None
            for row in sorted((r for r in records if r['series'] == series), key=lambda r: (r['start'], r['id'])):
                if component is not None and row['start'] <= component['end']:
                    component['end'] = max(component['end'], row['end'])
                else:
                    component = dict(row); merged.append(component)
        records = merged
    results = []
    for query in input_data['queries']:
        if type(query) is not dict:
            results.append({'id': None, 'type': None, 'series': None, 'error_code': 'invalid_query'}); continue
        common = {field: query.get(field) if type(query.get(field)) is str else None for field in ('id', 'type', 'series')}
        kind = query.get('type')
        if not all(type(query.get(field)) is str and query[field] for field in ('id', 'type', 'series')):
            results.append(dict(common, error_code='invalid_query')); continue
        if kind not in ('point', 'window', 'aggregate', 'coverage', 'gaps'):
            results.append(dict(common, error_code='unknown_query_type')); continue
        try:
            if kind == 'point': start = instant(query['at']); end = None
            else:
                start, end = instant(query['start']), instant(query['end'])
                if start >= end: raise ValueError('window')
        except (ValueError, TypeError, KeyError, OverflowError):
            results.append(dict(common, error_code='invalid_timestamp' if kind == 'point' else 'invalid_window')); continue
        matching = sorted([r for r in records if r['series'] == query['series'] and (r['start'] <= start < r['end'] if kind == 'point' else r['start'] < end and r['end'] > start)], key=lambda r: (r['start'], r['id']))
        result = dict(common, error=None)
        if kind in ('point', 'window'):
            result['data'] = [{'id': r['id'], 'start': stamp(r['start']), 'end': stamp(r['end']), 'value': r['value']} for r in matching]
        elif kind == 'aggregate':
            values = [r['value'] for r in matching]; op = query.get('op')
            if op not in ('count', 'avg', 'min', 'max', 'sum'):
                results.append(dict(common, error_code='invalid_query')); continue
            result['count'] = len(values)
            result['value'] = len(values) if op == 'count' else (input_data.get('options', {}).get('default_value') if not values else {'avg': lambda: sum(values) / len(values), 'min': lambda: min(values), 'max': lambda: max(values), 'sum': lambda: sum(values)}[op]())
        else:
            union = []
            for row in matching:
                a, b = max(row['start'], start), min(row['end'], end)
                if union and a <= union[-1][1]: union[-1][1] = max(union[-1][1], b)
                else: union.append([a, b])
            if kind == 'coverage':
                micros = sum((b - a) // timedelta(microseconds=1) for a, b in union)
                duration = (end - start) // timedelta(microseconds=1)
                result.update(covered_duration=rounded(Decimal(micros) / 1000000), coverage_ratio=rounded(Decimal(micros) / duration))
            else:
                gaps = []; cursor = start
                for a, b in union:
                    if cursor < a: gaps.append((cursor, a))
                    cursor = max(cursor, b)
                if cursor < end: gaps.append((cursor, end))
                result['gaps'] = [{'start': stamp(a), 'end': stamp(b), 'duration': rounded(Decimal((b-a) // timedelta(microseconds=1)) / 1000000)} for a, b in gaps]
        results.append(result)
    return results


def interval_answers(actual, input_data, workdir, args):
    for got, expected in zip(actual['results'], reference(input_data)):
        if args.get('kind') is not None and expected['type'] != args['kind']: continue
        if 'error_code' in expected:
            assert json_equal(got['error']['code'], expected.pop('error_code'))
            assert all((json_equal(got[k], v) for k, v in expected.items()))
        else: assert_matches(got, expected)


def point_answers(actual, input_data, workdir, args): interval_answers(actual, input_data, workdir, dict(args, kind='point'))
def window_answers(actual, input_data, workdir, args): interval_answers(actual, input_data, workdir, dict(args, kind='window'))
def aggregate_answers(actual, input_data, workdir, args): interval_answers(actual, input_data, workdir, dict(args, kind='aggregate'))
def coverage_answers(actual, input_data, workdir, args): interval_answers(actual, input_data, workdir, dict(args, kind='coverage'))
def gap_answers(actual, input_data, workdir, args): interval_answers(actual, input_data, workdir, dict(args, kind='gaps'))
def merge_answers(actual, input_data, workdir, args): interval_answers(actual, input_data, workdir, args)
def query_isolation(actual, input_data, workdir, args): interval_answers(actual, input_data, workdir, args)


def canonical_timestamps(actual, input_data, workdir, args):
    from functional_tests.P028.contracts import utc
    for result in actual['results']:
        for entry in result.get('data', []) + result.get('gaps', []):
            utc(entry['start']); utc(entry['end'])


def ingestion_counts(actual, input_data, workdir, args):
    assert json_equal(actual['summary']['intervals_ingested'], len(input_data['dataset']))
    assert json_equal(actual['summary']['series_count'], len({r['series'] for r in input_data['dataset']}))
