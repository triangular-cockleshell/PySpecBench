"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.jsonutil import json_equal
from functional_tests.shared.records import observe as check
from functional_tests.P013.checks import flags, output_projection
import yaml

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
    if requirement=='FR-01':
        # Representation acceptance/equivalence is distinct from rule semantics.
        alternate=copy.deepcopy(case['input'])
        alternate['definitions']=yaml.safe_load(alternate['definitions'])
        counterpart=solve(alternate)
        assert json_equal(output_projection(actual),output_projection(counterpart))
        return
    flags(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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
    "definitions": {"feature": {"enabled": True, "default": False,
        "rules": [{"id": "r", "conditions": [], "value": True, "rollout_percentage": 100}]}},
    "contexts": [{"user_id": "u"}], "emit_audit": False,
}
DECLARED_INPUT_PATH = ("definitions", "feature", "rules", 0, "rollout_percentage")


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), [1, 2], {"value": 1}], ids=["nan", "infinity", "array", "object"])
def test_reject_invalid_declared_input(solve, subject_session, invalid):
    # The declared rollout percentage is a finite number in [0,100]; FR-02
    # explicitly requires a diagnostic identifying the invalid flag/field.
    subject_session.call("solve", copy.deepcopy(DECLARED_INPUT_BASELINE))
    source = copy.deepcopy(DECLARED_INPUT_BASELINE)
    source["definitions"]["feature"]["rules"][0]["rollout_percentage"] = invalid
    with pytest.raises(ValueError) as error:
        solve(source)
    assert str(error.value).strip()


def test_rollout_context_key_order_and_hash_stability(solve, workdir):
    source={'definitions':{'界':{'enabled':True,'default':False,'rules':[{'id':'r','value':True,'conditions':[],'rollout_percentage':50,'key_attribute':'key'}]}},'contexts':[{'key':{'z':1,'a':['二',None]},'extra':True}]}
    other=copy.deepcopy(source);other['contexts']=[{'extra':True,'key':{'a':['二',None],'z':1}}]
    first,second=solve(source),solve(other)
    assert [row['matched_rule'] for row in first['evaluations']]==[row['matched_rule'] for row in second['evaluations']]
    flags(first,source,workdir,{'fr':'FR-07'})
    flags(second,other,workdir,{'fr':'FR-07'})
