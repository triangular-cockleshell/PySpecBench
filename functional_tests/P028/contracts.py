from datetime import datetime
from functional_tests.P028._common import integer, json_value, keys, number, text


def utc(value):
    text(value)
    assert value.endswith('Z') and len(value.rsplit('.', 1)[-1]) == 7
    try: parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as error: raise AssertionError('Result timestamp is not canonical UTC') from error
    assert parsed.isoformat(timespec='microseconds').replace('+00:00', 'Z') == value


def validate_output(actual, input_data, workdir):
    json_value(actual)
    keys(actual, ('results', 'summary'))
    keys(actual['summary'], ('intervals_ingested', 'series_count'))
    integer(actual['summary']['intervals_ingested']); integer(actual['summary']['series_count'])
    assert type(actual['results']) is list and len(actual['results']) == len(input_data['queries'])
    branches = {'point': ('data',), 'window': ('data',), 'aggregate': ('value', 'count'), 'coverage': ('covered_duration', 'coverage_ratio'), 'gaps': ('gaps',)}
    for result, query in zip(actual['results'], input_data['queries']):
        for field in ('id', 'type', 'series'):
            text(result[field], nullable=True)
            if type(query) is dict and type(query.get(field)) is str:
                assert result[field] == query[field]
        if result['error'] is not None:
            keys(result, ('id', 'type', 'series', 'error'), closed=True)
            keys(result['error'], ('code', 'message'))
            assert result['error']['code'] in {'unknown_query_type', 'invalid_window', 'invalid_timestamp', 'invalid_query'}
            text(result['error']['message'], nonempty=True)
            continue
        assert result['type'] in branches
        keys(result, ('id', 'type', 'series', 'error') + branches[result['type']], closed=True)
        if 'data' in result:
            assert type(result['data']) is list
            for record in result['data']:
                keys(record, ('id', 'start', 'end', 'value'))
                text(record['id'], nonempty=True); utc(record['start']); utc(record['end']); number(record['value'])
            assert result['data'] == sorted(result['data'], key=lambda r: (r['start'], r['id']))
        if 'count' in result:
            integer(result['count'])
            if result['value'] is not None: number(result['value'])
        if 'coverage_ratio' in result:
            number(result['covered_duration']); number(result['coverage_ratio'])
            assert result['covered_duration'] >= 0 and 0 <= result['coverage_ratio'] <= 1
        if 'gaps' in result:
            assert type(result['gaps']) is list
            for gap in result['gaps']:
                keys(gap, ('start', 'end', 'duration')); utc(gap['start']); utc(gap['end']); number(gap['duration'])
                assert gap['duration'] > 0
            assert result['gaps'] == sorted(result['gaps'], key=lambda g: g['start'])
