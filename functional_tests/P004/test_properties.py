"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.records import check
from functional_tests.P004.checks import plugins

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
    plugins(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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


DECLARED_INPUT_PROBES = ('version-nan', 'version-infinity', 'version-number', 'version-object')


def _declared_input_pair(probe):
    control = {'plugins': [{'name': 'domain_probe', 'version': '1.0', 'entry_point': 'probe:Plugin', 'hooks': []}]}
    malformed = copy.deepcopy(control)
    if probe == 'version-nan':
        malformed['plugins'][0]['version'] = float('nan')
    elif probe == 'version-infinity':
        malformed['plugins'][0]['version'] = float('inf')
    elif probe == 'version-number':
        malformed['plugins'][0]['version'] = 1
    elif probe == 'version-object':
        malformed['plugins'][0]['version'] = {'major': 1}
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
    # Manifest diagnostics must identify a cause; no literal wording is fixed.
    assert str(error.value).strip()
