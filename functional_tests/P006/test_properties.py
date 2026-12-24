"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.records import observe as check
from functional_tests.P006.checks import secrets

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
    secrets(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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


DECLARED_INPUT_PROBES = ('entropy-nan', 'entropy-infinity', 'files-not-list', 'file-id-not-string')


def _declared_input_pair(probe):
    control = {'files': [{'id': 'safe.env', 'content': 'NORMAL=plain\n', 'format': 'env'}], 'options': {'entropy_threshold': 4.5}}
    malformed = copy.deepcopy(control)
    if probe == 'entropy-nan':
        malformed['options']['entropy_threshold'] = float('nan')
    elif probe == 'entropy-infinity':
        malformed['options']['entropy_threshold'] = float('inf')
    elif probe == 'files-not-list':
        malformed['files'] = {'file': control['files'][0]}
    elif probe == 'file-id-not-string':
        malformed['files'][0]['id'] = 7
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


def test_error_does_not_echo_unredacted_secret(solve):
    secret='unique-sensitive-full-value-2468'
    with pytest.raises(ValueError) as error:
        solve({'files':[{'id':'f.json','content':'{"password":"'+secret+'", broken'}]})
    assert str(error.value).strip() and secret not in str(error.value)
