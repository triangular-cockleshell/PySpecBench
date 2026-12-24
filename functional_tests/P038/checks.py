"""Lifecycle counts include pending messages and the unhandled overlap."""
from functional_tests.P028._common import json_chain
from functional_tests.shared.jsonutil import json_equal


def lifecycle_accounting(actual, input_data, workdir, args):
    summary = actual['summary']
    assert json_chain(summary['processed'], len(actual['processed']), sum((a['processed'] for a in actual['actors'])))
    assert json_equal(summary['rejected'], len(actual['rejected'])) and json_equal(summary['dead'], len(actual['dead_letters']))
    assert json_equal(summary['terminated_actors'], sum((a['terminated'] for a in actual['actors'])))
    unhandled = {d['message_id'] for d in actual['dead_letters'] if d['reason'] == 'unhandled'}
    assert json_equal(summary['unhandled'], len(unhandled))
    processed = {p['message_id'] for p in actual['processed']}; rejected = {p['message_id'] for p in actual['rejected']}; dead = {p['message_id'] for p in actual['dead_letters']}
    assert not processed & rejected and not rejected & dead
    assert json_equal(processed & dead, unhandled)
    assert json_equal(summary['messages'], summary['processed'] + summary['rejected'] + summary['dead'] - summary['unhandled'] + summary['pending'])
    assert json_equal(summary['messages'], len(actual['snapshot']['seen_message_ids']))


def snapshot_clock(actual, input_data, workdir, args):
    assert json_equal(actual['snapshot']['next_tick'], input_data.get('snapshot', {}).get('next_tick', 0) + input_data['ticks'])
    assert set(m['id'] for m in input_data.get('messages', [])) <= set(actual['snapshot']['seen_message_ids'])


def actor_states_exact(actual, input_data, workdir, args):
    """User state is a complete value, while actor report fields may be extended."""
    assert json_equal({actor['id']: actor['state'] for actor in actual['actors']}, args['states'])


def snapshot_actor_states_match(actual, input_data, workdir, args):
    """A continuation snapshot preserves the same complete actor state values."""
    assert json_equal({actor['id']: actor['state'] for actor in actual['snapshot']['actors']},
                      {actor['id']: actor['state'] for actor in actual['actors']})
