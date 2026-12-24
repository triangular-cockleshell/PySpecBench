"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.jsonutil import json_equal
from functional_tests.shared.records import observe as check
from functional_tests.P003.checks import limiter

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
    limiter(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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


DECLARED_INPUT_PROBES = ('timestamp-nan', 'refill-infinity', 'events-not-list', 'event-key-not-string')


def _declared_input_pair(probe):
    control = {'mode': 'token_bucket', 'capacity': 2, 'refill_per_second': 1, 'events': [{'id': 'r1', 'timestamp_ms': 0, 'key': 'client'}]}
    malformed = copy.deepcopy(control)
    if probe == 'timestamp-nan':
        malformed['events'][0]['timestamp_ms'] = float('nan')
    elif probe == 'refill-infinity':
        malformed['refill_per_second'] = float('inf')
    elif probe == 'events-not-list':
        malformed['events'] = {'event': control['events'][0]}
    elif probe == 'event-key-not-string':
        malformed['events'][0]['key'] = 7
    else:
        raise AssertionError(f"Unknown trusted fixture: {probe}")
    return control, malformed


@pytest.mark.parametrize("probe", DECLARED_INPUT_PROBES)
def test_reject_invalid_declared_field(solve, subject_session, probe):
    control, malformed = _declared_input_pair(probe)
    # Establish that the declared-field baseline is accepted before rejection.
    subject_session.call("solve", control)
    with pytest.raises(ValueError) as error:
        solve(malformed)
    assert str(error.value).strip()


def test_per_key_equal_time_preserving_permutation(solve, workdir):
    source={'mode':'token_bucket','capacity':1,'refill_per_second':1,'events':[
        {'id':'a1','key':'a','timestamp_ms':0},{'id':'b1','key':'b','timestamp_ms':0},
        {'id':'a2','key':'a','timestamp_ms':0},{'id':'b2','key':'b','timestamp_ms':0}]}
    other={**source,'events':[source['events'][1],source['events'][0],source['events'][3],source['events'][2]]}
    outputs=[solve(source),solve(other)]
    # Only the documented decision fields are invariant; input-specific report metadata may differ.
    core=lambda out:{d['id']:{k:d[k] for k in ('allowed','remaining','retry_after')} for d in out['decisions']}
    assert json_equal(core(outputs[0]),core(outputs[1]))
    for result,inp in zip(outputs,(source,other)):limiter(result,inp,workdir,{'fr':'FR-09'})
