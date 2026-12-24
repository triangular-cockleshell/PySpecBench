import json
import pathlib

import pytest

from functional_tests.shared.jsonutil import json_equal, assert_matches

from functional_tests.shared.case_runner import load_cases

_PUBLIC_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "public_cases.json")
_HIDDEN_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")

PUBLIC = [c["input"] for c in _PUBLIC_CASES if c.get("expect_error") is None]
HIDDEN = [c["input"] for c in _HIDDEN_CASES if c.get("expect_error") is None]
ALL_INPUTS = PUBLIC + HIDDEN
ERROR_CASES = [c for c in _PUBLIC_CASES + _HIDDEN_CASES if c.get("expect_error")]


def _large_input(messages=20000, actors=200):
    actor_list = [
        {
            "id": f"a{i}",
            "initial_state": {"n": 0},
            "capacity": 1000,
            "max_restarts": 1,
            "handlers": [{"on": "inc", "ops": [{"op": "increment", "field": "n", "amount": 1}]}],
        }
        for i in range(actors)
    ]
    msg_list = [
        {"id": f"m{i}", "tick": i % 300, "to": f"a{i % actors}", "type": "inc", "payload": {}}
        for i in range(messages)
    ]
    return {"actors": actor_list, "messages": msg_list, "ticks": 300}


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(solve, inp):
    assert json_equal(solve(inp), solve(inp))


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P038.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


@pytest.mark.parametrize('requirement', ['FR-09', 'FR-10'], ids=lambda value: value)
def test_accountability_every_message_accounted(solve, requirement):
    for inp in ALL_INPUTS:
        out = solve(inp); summary = out['summary']
        processed = {p['message_id'] for p in out['processed']}; rejected = {p['message_id'] for p in out['rejected']}
        dead = {p['message_id'] for p in out['dead_letters']}
        unhandled = {p['message_id'] for p in out['dead_letters'] if p['reason'] == 'unhandled'}
        if requirement is None or requirement == 'FR-09':
            assert json_equal(processed & dead, unhandled)
            assert not rejected & dead
        if requirement is None or requirement == 'FR-10':
            assert json_equal(summary['messages'], summary['processed'] + summary['rejected'] + summary['dead'] - summary['unhandled'] + summary['pending'])
            assert not processed & rejected
            assert set(m['id'] for m in inp.get('messages', [])) <= set(out['snapshot']['seen_message_ids'])


def test_fifo_per_actor(solve):
    inp = {
        "actors": [
            {
                "id": "a",
                "initial_state": {"seen": []},
                "capacity": 100,
                "max_restarts": 1,
                "handlers": [{"on": "t", "ops": [{"op": "append", "field": "seen", "item": "x"}]}],
            }
        ],
        "messages": [
            {"id": f"m{i}", "tick": 0, "to": "a", "type": "t", "payload": {}}
            for i in range(10)
        ],
        "ticks": 10,
    }
    out = solve(inp)
    order = [p["message_id"] for p in out["processed"] if p["actor"] == "a"]
    assert json_equal(order, [f'm{i}' for i in range(10)])


def test_terminated_actor_messages_dead(solve):
    inp = {
        "actors": [
            {
                "id": "a",
                "initial_state": {},
                "capacity": 5,
                "max_restarts": 0,
                "handlers": [{"on": "boom", "ops": [{"op": "error"}]}],
            }
        ],
        "messages": [
            {"id": "m1", "tick": 0, "to": "a", "type": "boom", "payload": {}},
            {"id": "m2", "tick": 1, "to": "a", "type": "boom", "payload": {}},
        ],
        "ticks": 2,
    }
    out = solve(inp)
    assert out["actors"][0]["terminated"] is True
    assert any((json_equal(d['message_id'], 'm2') for d in out['dead_letters']))


def _actor(identity, ops=None, **extra):
    result = {"id": identity, "initial_state": {}, "capacity": 8, "max_restarts": 1,
              "handlers": [{"on": "go", "ops": ops or []}]}
    result.update(extra)
    return result


def _message(identity, to="a", tick=0, **extra):
    return {"id": identity, "tick": tick, "to": to, "type": "go", "payload": {}, **extra}


@pytest.mark.parametrize('requirement', ['FR-05', 'FR-08', 'FR-10'], ids=lambda value: value)
def test_snapshot_continuation_preserves_mailboxes_clock_and_logs(solve, requirement):
    import copy
    inp = {'actors': [_actor('a', [{'op': 'increment', 'field': 'n', 'amount': 1}], capacity=2)],
           'messages': [_message('m0'), _message('m1'), _message('m2'), _message('later', tick=3)], 'ticks': 1}
    def observable(value):
        return {
            'actors': [{key: actor[key] for key in ('id', 'state', 'terminated', 'restarts', 'processed')} for actor in value['actors']],
            'processed': [{key: row[key] for key in ('tick', 'actor', 'message_id')} for row in value['processed']],
            'rejected': [{key: row[key] for key in ('tick', 'actor', 'message_id', 'reason')} for row in value['rejected']],
            'dead_letters': [{key: row[key] for key in ('tick', 'message_id', 'reason')} for row in value['dead_letters']],
            'summary': {key: value['summary'][key] for key in ('messages', 'processed', 'rejected', 'dead', 'unhandled', 'pending', 'terminated_actors')},
            'snapshot_cursors': {key: value['snapshot'][key] for key in ('format_version', 'next_tick', 'seen_message_ids', 'next_generated_sequence', 'next_arrival_sequence')},
        }
    first = solve(inp); snapshot = json.loads(json.dumps(first['snapshot'], allow_nan=False)); before = copy.deepcopy(snapshot)
    zero = solve({'snapshot': snapshot, 'ticks': 0})
    if requirement is None or requirement == 'FR-10':
        assert json_equal(observable(zero), observable(first))
        assert json_equal(snapshot, before)
    # Resume the zero-tick call's actual snapshot to prove its pending work survived.
    resumed = solve({'snapshot': zero['snapshot'], 'ticks': 4}); uninterrupted = solve({**inp, 'ticks': 5})
    if requirement is None or requirement == 'FR-05':
        assert [p['tick'] for p in resumed['processed'] if p['message_id'] == 'later'] == [3]
        assert not any(p['message_id'] == 'later' for p in first['processed'])
    if requirement is None or requirement == 'FR-08':
        assert first['summary']['rejected'] == 1
        assert [p['message_id'] for p in first['rejected']] == ['m2']
        assert not any(p['message_id'] == 'm2' for p in resumed['processed'])
    if requirement is None or requirement == 'FR-10':
        assert first['summary']['processed'] == 1 and first['summary']['pending'] == 2
        assert json_equal(snapshot, before)
        assert json_equal(observable(resumed), observable(uninterrupted))
        assert json_equal(resumed['actors'][0]['state'], {'n': 3})
        assert [p['tick'] for p in resumed['processed']] == [0, 1, 3]


@pytest.mark.parametrize('requirement', ['FR-03', 'FR-04', 'FR-06'], ids=lambda value: value)
def test_next_tick_emission_and_reply_sender_routing(solve, requirement):
    inp = {'actors': [_actor('requester', [{'op': 'send', 'to': 'worker', 'type': 'go', 'payload': {'q': 1}}]),
                      _actor('worker', [{'op': 'reply', 'type': 'reply', 'payload': {'ok': True}}])],
           'messages': [_message('request', 'requester', reply_to='a-message-id-not-a-route')], 'ticks': 1}
    first = solve(inp); second = solve({'snapshot': first['snapshot'], 'ticks': 1}); third = solve({'snapshot': second['snapshot'], 'ticks': 1})
    def messages(value, identity):
        if isinstance(value, dict):
            if value.get('id') == identity and 'payload' in value and 'type' in value: yield value
            for nested in value.values(): yield from messages(nested, identity)
        elif isinstance(value, list):
            for nested in value: yield from messages(nested, identity)
    if requirement is None or requirement == 'FR-03':
        assert json_equal([(p['tick'], p['actor'], p['message_id']) for p in first['processed']], [(0, 'requester', 'request')])
        assert json_equal((second['processed'][-1]['tick'], second['processed'][-1]['actor']), (1, 'worker'))
        assert json_equal((third['processed'][-1]['tick'], third['processed'][-1]['actor']), (2, 'requester'))
    if requirement is None or requirement == 'FR-04':
        sent = list(messages(first['snapshot'], 'generated:0'))
        assert sent and all((json_equal(m['to'], 'worker') and json_equal(m['sender'], 'requester') and json_equal(m['type'], 'go') and json_equal(m['payload'], {'q': 1}) for m in sent))
    if requirement is None or requirement == 'FR-06':
        replies = list(messages(second['snapshot'], 'generated:1'))
        assert replies and all((json_equal(m['to'], 'requester') and json_equal(m['sender'], 'worker') and json_equal(m['reply_to'], 'generated:0') for m in replies))
        assert json_equal(third['processed'][-1]['message_id'], 'generated:1') and json_equal(third['processed'][-1]['actor'], 'requester')


@pytest.mark.parametrize('requirement', ['FR-05', 'FR-06'], ids=lambda value: value)
def test_explicit_reply_target_overrides_sender_and_delay(solve, requirement):
    inp = {'actors': [_actor('a', [{'op': 'reply', 'to': 'b', 'type': 'go', 'payload': 7, 'delay_ticks': 2}]), _actor('b')],
           'messages': [_message('m', sender='undeclared', reply_to='correlation-only')], 'ticks': 3}
    first = solve(inp); resumed = solve({'snapshot': first['snapshot'], 'ticks': 1})
    if requirement is None or requirement == 'FR-05':
        assert json_equal(len(first['processed']), 1) and json_equal(first['summary']['pending'], 1)
        assert json_equal(resumed['processed'][-1]['tick'], 3)
    if requirement is None or requirement == 'FR-06':
        assert json_equal(resumed['processed'][-1]['actor'], 'b') and json_equal(resumed['processed'][-1]['message_id'], 'generated:0')
        assert json_equal(resumed['dead_letters'], [])


def test_handler_failure_rolls_back_generated_ids_and_scheduler(solve):
    bad = [{"op": "set", "field": "dirty", "value": True}, {"op": "send", "to": "b", "type": "go", "payload": {}}, {"op": "error"}]
    actor = _actor("a", bad, initial_state={"clean": 1})
    actor["handlers"].append({"on": "ok", "ops": [{"op": "send", "to": "b", "type": "go", "payload": {}}]})
    first = solve({"actors": [actor, _actor("b")], "messages": [_message("bad"), _message("ok", type="ok")], "ticks": 1})
    assert json_equal(first['actors'][0]['state'], {'clean': 1})
    assert json_equal(first['actors'][0]['restarts'], 1) and (not first['actors'][0]['terminated'])
    assert json_equal(first['snapshot']['next_generated_sequence'], 0)
    assert "generated:0" not in first["snapshot"]["seen_message_ids"]
    assert json_equal(first['summary']['messages'], 2) and json_equal(first['summary']['pending'], 1)
    final = solve({"snapshot": first["snapshot"], "ticks": 2})
    assert json_equal([p['message_id'] for p in final['processed']], ['bad', 'ok', 'generated:0'])
    assert json_equal(final['snapshot']['next_generated_sequence'], 1)
    assert json_equal(final['summary']['messages'], 3)


def test_generated_identity_skips_historical_external_id(solve):
    first = solve({"actors": [_actor("a", [{"op": "send", "to": "a", "type": "none", "payload": None}])],
                   "messages": [_message("generated:0")], "ticks": 2})
    assert json_equal([p['message_id'] for p in first['processed']], ['generated:0', 'generated:1'])
    assert json_equal(first['snapshot']['next_generated_sequence'], 2)
    for identity in ["generated:0", "generated:1"]:
        with pytest.raises(ValueError):
            solve({"snapshot": first["snapshot"], "messages": [_message(identity, tick=2)], "ticks": 1})


def test_snapshot_rejects_past_delivery_and_actor_declarations(solve):
    first = solve({"actors": [_actor("a")], "ticks": 2})
    with pytest.raises(ValueError): solve({"snapshot": first["snapshot"], "actors": [], "ticks": 0})
    with pytest.raises(ValueError): solve({"snapshot": first["snapshot"], "messages": [_message("past", tick=1)], "ticks": 1})
    with pytest.raises(ValueError): solve({"snapshot": {}, "ticks": 1})


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-03'], ids=lambda value: value)
def test_selection_order_uses_arrival_before_actor_id(solve, requirement):
    out = solve({'actors': [_actor('a'), _actor('z')],
                 'messages': [_message('z-first', 'z'), _message('a-second', 'a'), _message('z-next', 'z')], 'ticks': 2})
    if requirement is None or requirement == 'FR-02':
        assert json_equal([p['message_id'] for p in out['processed']], ['z-first', 'a-second', 'z-next'])
    if requirement is None or requirement == 'FR-03':
        assert json_equal([(p['tick'], p['actor']) for p in out['processed']], [(0, 'z'), (0, 'a'), (1, 'z')])


@pytest.mark.parametrize('requirement', ['FR-07', 'FR-08'], ids=lambda value: value)
def test_restart_boundary_drains_fifo_and_late_deliveries(solve, requirement):
    actor = _actor('a', [{'op': 'error'}], max_restarts=1)
    out = solve({'actors': [actor], 'messages': [_message('first'), _message('second'), _message('queued'), _message('late', tick=3)], 'ticks': 4})
    if requirement is None or requirement == 'FR-07':
        assert json_equal(out['actors'][0]['restarts'], 1) and out['actors'][0]['terminated'] is True
        assert json_equal([p['message_id'] for p in out['processed']], ['first', 'second'])
        assert json_equal([(p['message_id'], p['tick']) for p in out['dead_letters'] if json_equal(p['message_id'], 'queued')], [('queued', 1)])
    if requirement is None or requirement == 'FR-08':
        assert json_equal([(p['message_id'], p['tick']) for p in out['dead_letters'] if json_equal(p['message_id'], 'late')], [('late', 3)])


def test_state_ops_literal_fields_remove_whole_value(solve):
    ops = [{"op": "increment", "field": "a.b", "amount": 2.5}, {"op": "append", "field": "new", "item": None},
           {"op": "remove", "field": "items"}, {"op": "remove", "field": "missing"}]
    out = solve({"actors": [_actor("a", ops, initial_state={"items": [1, 2]})], "messages": [_message("m")], "ticks": 1})
    assert json_equal(out['actors'][0]['state'], {'a.b': 2.5, 'new': [None]})


def test_unroutable_reply_is_supervised_failure(solve):
    out = solve({"actors": [_actor("a", [{"op": "reply", "type": "go", "payload": None}], max_restarts=0)],
                 "messages": [_message("m", reply_to="b")], "ticks": 1})
    assert out['actors'][0]['terminated'] and json_equal(out['actors'][0]['restarts'], 0)
    assert json_equal(out['snapshot']['next_generated_sequence'], 0)


def test_unhandled_message_is_processed_and_dead_lettered(solve):
    out = solve({'actors': [_actor('a')], 'messages': [_message('unhandled', type='absent')], 'ticks': 1})
    assert json_equal([p['message_id'] for p in out['processed']], ['unhandled'])
    assert json_equal([(p['message_id'], p['reason']) for p in out['dead_letters']], [('unhandled', 'unhandled')])
