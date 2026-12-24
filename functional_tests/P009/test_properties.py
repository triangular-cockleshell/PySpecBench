"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.records import check
from functional_tests.P009.checks import rendering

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
            # The task specifies both coordinates, without prescribing label order.
            labelled = (
                re.search(rf"\bline\s*[:=]?\s*{line}\b", message, re.I)
                and re.search(rf"\bcol(?:umn)?\s*[:=]?\s*{column}\b", message, re.I)
            )
            compact = re.search(rf"\b{line}\s*:\s*{column}\b", message)
            assert labelled or compact, (case["name"], message)
        paths = case.get("sorted_error_paths")
        if paths:
            # A path such as "z" must not match the letter inside prose such
            # as "unrecognized". No fixed English message template is required.
            matches = [re.search(r'(?<![\w.])' + re.escape(path) + r'(?![\w.])', message)
                       for path in paths]
            assert all(matches), (case['name'], message)
            positions = [match.start() for match in matches]
            assert positions == sorted(positions)
        return
    actual = solve(case["input"])
    rendering(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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


DECLARED_INPUT_BASELINE = {"template": "literal", "data": {}}
DECLARED_INPUT_PATH = ("template",)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), [1, 2], {"value": 1}], ids=["nan", "infinity", "array", "object"])
def test_reject_invalid_declared_input(solve, subject_session, invalid):
    # template is explicitly a string; invalid call-level types raise ValueError.
    # This does not add a recursive rejection policy for unused context entries.
    subject_session.call("solve", copy.deepcopy(DECLARED_INPUT_BASELINE))
    source = copy.deepcopy(DECLARED_INPUT_BASELINE)
    source["template"] = invalid
    with pytest.raises(ValueError):
        solve(source)


def test_success_reporting_lists_empty(solve):
    actual=solve({'template':'literal','data':{}})
    assert actual['warnings']==actual['errors']==[]
