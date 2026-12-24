"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.records import observe as check
from functional_tests.P012.checks import correlation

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
    correlation(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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
    "logs": [{"log_id": "l", "trace_id": "t", "event": "start", "service": "s",
              "severity": "INFO", "timestamp": "2024-01-01T00:00:00Z"}],
    "options": {"max_gap_seconds": 60},
}
DECLARED_INPUT_PATH = ("options", "max_gap_seconds")


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), [1, 2], {"value": 1}], ids=["nan", "infinity", "array", "object"])
def test_reject_invalid_declared_input(solve, subject_session, invalid):
    # errors explicitly specifies ValueError unless max_gap_seconds is positive
    # and finite; this probe changes no log field or undeclared property.
    subject_session.call("solve", copy.deepcopy(DECLARED_INPUT_BASELINE))
    source = copy.deepcopy(DECLARED_INPUT_BASELINE)
    source["options"]["max_gap_seconds"] = invalid
    with pytest.raises(ValueError):
        solve(source)
