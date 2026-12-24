from functional_tests.shared.jsonutil import json_equal
def reference(input_data):
    states = {}; trace = []; stats = dict(hits=0, misses=0, invalidations=0, writebacks=0, bus_messages=0)
    for event in input_data['events']:
        line = states.setdefault(event['address'], {str(i): 'invalid' for i in range(input_data['num_caches'])})
        cache = str(event['cache']); old = line[cache]; bus = None
        peers = [key for key, value in line.items() if key != cache and value != 'invalid']
        if event['op'] in ('read', 'write'): stats['misses' if old == 'invalid' else 'hits'] += 1
        if event['op'] == 'read' and old == 'invalid':
            bus = 'read'; line[cache] = 'shared' if peers else 'exclusive'
            for key in peers: line[key] = 'shared'
        elif event['op'] == 'write':
            bus = 'write' if old in ('invalid', 'shared') else None
            line[cache] = 'modified'; stats['invalidations'] += len(peers)
            for key in peers: line[key] = 'invalid'
        elif event['op'] == 'evict':
            if old == 'modified': bus = 'write'; stats['writebacks'] += 1
            line[cache] = 'invalid'
        stats['bus_messages'] += bus is not None
        trace.append(dict(event, old_state=old, new_state=line[cache], bus_message=bus))
    return dict(trace=trace, final_states=states, stats=stats, violations=[])


def protocol_trace(actual, input_data, workdir, args):
    assert json_equal(actual, reference(input_data))


def initial_states(actual, input_data, workdir, args):
    seen = set()
    for entry in actual['trace']:
        identity = entry['address'], entry['cache']
        if identity not in seen: assert json_equal(entry['old_state'], 'invalid')
        # Peer operations can change a line before its cache's first local event.
        seen.update((entry['address'], cache) for cache in range(input_data['num_caches']))


def read_transitions(actual, input_data, workdir, args):
    expected = reference(input_data)
    for got, want in zip(actual['trace'], expected['trace']):
        if want['op'] == 'read': assert all((json_equal(got[key], value) for key, value in want.items()))


def write_transitions(actual, input_data, workdir, args):
    expected = reference(input_data)
    for got, want in zip(actual['trace'], expected['trace']):
        if want['op'] == 'write': assert all((json_equal(got[key], value) for key, value in want.items()))
    assert json_equal(actual['stats']['invalidations'], expected['stats']['invalidations'])


def eviction_transitions(actual, input_data, workdir, args):
    expected = reference(input_data)
    for got, want in zip(actual['trace'], expected['trace']):
        if want['op'] == 'evict': assert all((json_equal(got[key], value) for key, value in want.items()))
    assert json_equal(actual['stats']['writebacks'], expected['stats']['writebacks'])


def trace_metadata(actual, input_data, workdir, args):
    assert json_equal(len(actual['trace']), len(input_data['events']))
    for got, event in zip(actual['trace'], input_data['events']):
        assert all((json_equal(got[key], event[key]) for key in ('t', 'cache', 'op', 'address')))
        assert got['old_state'] in {'invalid', 'shared', 'exclusive', 'modified'}
        assert got['new_state'] in {'invalid', 'shared', 'exclusive', 'modified'}
        assert got['bus_message'] in (None, 'read', 'write')


def hit_miss_counters(actual, input_data, workdir, args):
    expected = reference(input_data)['stats']
    assert all((json_equal(actual['stats'][key], expected[key]) for key in ('hits', 'misses')))


def bus_counters(actual, input_data, workdir, args):
    expected = reference(input_data)['stats']
    assert all((json_equal(actual['stats'][key], expected[key]) for key in ('bus_messages', 'invalidations', 'writebacks')))


def final_states(actual, input_data, workdir, args):
    assert json_equal(actual['final_states'], reference(input_data)['final_states'])
