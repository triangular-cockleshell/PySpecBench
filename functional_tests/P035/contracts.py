from functional_tests.P028._common import integer, json_value, keys, text

STATES = {'invalid', 'shared', 'exclusive', 'modified'}


def validate_output(actual, input_data, workdir):
    json_value(actual)
    if 'states' in input_data:
        keys(actual, ('violations',)); assert type(actual['violations']) is list
        for entry in actual['violations']:
            keys(entry, ('address', 'event_index', 'description'))
            text(entry['address']); integer(entry['event_index'])
            assert entry['event_index'] == input_data['event_index']
            assert entry['address'] in input_data['states']
            text(entry['description'], nonempty=True)
        addresses = [entry['address'] for entry in actual['violations']]
        assert addresses == sorted(set(addresses)), 'Invariant reports must be unique and sorted by address'
        return
    keys(actual, ('trace', 'final_states', 'stats', 'violations'))
    assert type(actual['trace']) is list and type(actual['violations']) is list and type(actual['final_states']) is dict
    assert len(actual['trace']) == len(input_data['events'])
    for trace, event in zip(actual['trace'], input_data['events']):
        keys(trace, ('t', 'cache', 'op', 'address', 'old_state', 'new_state', 'bus_message'))
        integer(trace['t']); integer(trace['cache'])
        for field in ('t', 'cache', 'op', 'address'): assert trace[field] == event[field]
        assert trace['old_state'] in STATES and trace['new_state'] in STATES
        assert trace['bus_message'] in (None, 'read', 'write')
    assert set(actual['final_states']) == {e['address'] for e in input_data['events']}
    for line in actual['final_states'].values():
        assert set(line) == {str(i) for i in range(input_data['num_caches'])}
        assert set(line.values()) <= STATES
    keys(actual['stats'], ('hits', 'misses', 'invalidations', 'writebacks', 'bus_messages'))
    for name in ('hits', 'misses', 'invalidations', 'writebacks', 'bus_messages'): integer(actual['stats'][name])
    for entry in actual['violations']: keys(entry, ('event_index', 'description')); integer(entry['event_index']); text(entry['description'], nonempty=True)
