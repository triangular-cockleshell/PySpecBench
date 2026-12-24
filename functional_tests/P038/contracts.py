from functional_tests.P028._common import integer, json_value, keys, text


def validate_output(actual, input_data, workdir):
    json_value(actual); keys(actual, ('actors', 'processed', 'rejected', 'dead_letters', 'summary', 'snapshot'))
    assert type(actual['actors']) is list
    for actor in actual['actors']:
        keys(actor, ('id', 'state', 'terminated', 'restarts', 'processed')); text(actor['id'], nonempty=True)
        assert type(actor['state']) is dict and type(actor['terminated']) is bool
        integer(actor['restarts']); integer(actor['processed'])
    for name, fields in [('processed', ('tick', 'actor', 'message_id')), ('rejected', ('tick', 'actor', 'message_id', 'reason')), ('dead_letters', ('tick', 'message_id', 'reason'))]:
        assert type(actual[name]) is list
        for entry in actual[name]:
            keys(entry, fields); integer(entry['tick']); text(entry['message_id'], nonempty=True)
            if 'reason' in entry: text(entry['reason'], nonempty=True)
    summary = actual['summary']; keys(summary, ('messages', 'processed', 'rejected', 'dead', 'terminated_actors', 'unhandled', 'pending'))
    for name in ('messages', 'processed', 'rejected', 'dead', 'terminated_actors', 'unhandled', 'pending'): integer(summary[name])
    snapshot = actual['snapshot']
    keys(snapshot, ('format_version', 'next_tick', 'actors', 'scheduled_messages', 'seen_message_ids', 'next_generated_sequence', 'next_arrival_sequence', 'logs'))
    integer(snapshot['format_version'], 1); integer(snapshot['next_tick'])
    assert snapshot['format_version'] == 1
    assert snapshot['next_tick'] == input_data.get('snapshot', {}).get('next_tick', 0) + input_data['ticks']
    integer(snapshot['next_generated_sequence']); integer(snapshot['next_arrival_sequence'])
    assert type(snapshot['seen_message_ids']) is list and len(set(snapshot['seen_message_ids'])) == len(snapshot['seen_message_ids'])
