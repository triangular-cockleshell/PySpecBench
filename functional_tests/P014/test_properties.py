"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.jsonutil import json_equal
from functional_tests.shared.records import observe as check
from functional_tests.P014.checks import bus

CASES = json.loads((Path(__file__).parent / "cases" / "properties_cases.json").read_text(encoding="utf-8"))


def _evaluate(solve, workdir, requirement, case):
    if case.get("expect_error"):
        with pytest.raises(ValueError) as error:
            solve(case["input"])
        message = str(error.value)
        assert message.strip(), case["name"]
        for text in case.get("error_contains", []):
            assert text.lower() in message.lower(), (case["name"], message)
        position = case.get("error_position")
        if position:
            line, column = position["line"], position["column"]
            labelled = re.search(rf"(?is)line\s*[:=]?\s*{line}\b.*?(?:column|col)\s*[:=]?\s*{column}\b", message)
            compact = re.search(rf"\b{line}\s*:\s*{column}\b", message)
            assert labelled or compact, (case["name"], message)
        paths = case.get("sorted_error_paths")
        if paths:
            positions = [message.index(path) for path in paths]
            assert positions == sorted(positions)
        return
    actual = solve(case["input"])
    bus(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


@pytest.mark.parametrize("requirement", list(CASES), ids=list(CASES))
def test_requirement(solve, workdir, requirement):
    assert CASES[requirement], "A scored requirement needs a concrete fixture"
    failures = []
    for case in CASES[requirement]:
        failure = check(case["name"] + "[" + requirement + "]",
                        lambda c=case: _evaluate(solve, workdir, requirement, c), [requirement])
        if failure:
            failures.append(case["name"] + ": " + failure)
    assert not failures, "\n".join(failures)


DECLARED_INPUT_BASELINE = {
    "events": [{"id": "e", "type": "event", "topic": "topic", "payload": [1, 2]}],
    "subscriptions": [], "replays": [],
}
DECLARED_INPUT_PATH = ("events", 0, "payload")


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), (1, 2), {1: "numeric-key"}], ids=["nan", "infinity", "tuple", "object-key"])
def test_reject_invalid_declared_input(solve, subject_session, invalid):
    # FR-01 requires payload validation as a finite JSON value, and constraints
    # explicitly requires descriptive ValueError messages for all errors.
    subject_session.call("solve", copy.deepcopy(DECLARED_INPUT_BASELINE))
    source = copy.deepcopy(DECLARED_INPUT_BASELINE)
    source["events"][0]["payload"] = invalid
    with pytest.raises(ValueError) as error:
        solve(source)
    assert str(error.value).strip()


def test_replay_union_idempotence(solve, workdir):
    source={'events':[{'id':str(i),'type':'event','topic':'t','payload':{'items':[i]}} for i in range(3)],'subscriptions':[{'id':'s','patterns':['**'],'after_event':3}], 'replays':[{'id':'s','from_offset':0}]}
    doubled={**source,'replays':source['replays']*2}
    first,second=solve(source),solve(doubled)
    # Replay idempotence constrains semantic fields, not unrelated report extensions.
    core=lambda out:{k:out[k] for k in ('deliveries','offsets','topic_counts','undelivered')}
    assert json_equal(core(first),core(second))
    assert [(e['id'],e['original_offset']) for e in first['duplicates_skipped']]==[(e['id'],e['original_offset']) for e in second['duplicates_skipped']]
    bus(second,doubled,workdir,{'fr':'FR-05'})
