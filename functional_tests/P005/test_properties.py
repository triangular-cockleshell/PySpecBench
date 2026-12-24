"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.records import observe as check
from functional_tests.P005.checks import document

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
    document(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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


DECLARED_INPUT_PROBES = ('toml-nan', 'toml-infinity', 'toml-list', 'toml-object')


def _declared_input_pair(probe):
    control = {'toml': '[project]\nname="demo"\nversion="1.0"\n', 'mode': 'minimal', 'emit_normalized': False}
    malformed = copy.deepcopy(control)
    if probe == 'toml-nan':
        malformed['toml'] = float('nan')
    elif probe == 'toml-infinity':
        malformed['toml'] = float('inf')
    elif probe == 'toml-list':
        malformed['toml'] = [control['toml']]
    elif probe == 'toml-object':
        malformed['toml'] = {'document': control['toml']}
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


@pytest.mark.parametrize('requirement',['FR-09','FR-10'],ids=['FR-09','FR-10'])
def test_normalization_stable_idempotent(solve, workdir, requirement):
    source=next(c['input'] for c in CASES[requirement] if c['input'].get('emit_normalized'))
    first=solve(source);again=solve(copy.deepcopy(source))
    if requirement=='FR-09':assert first['normalized_toml']==again['normalized_toml']
    normalized=solve({**source,'toml':first['normalized_toml']})
    if requirement=='FR-09':assert normalized['normalized_toml']==first['normalized_toml']
    document(first,source,workdir,{'fr':requirement})
    if requirement=='FR-10':document(normalized,source,workdir,{'fr':requirement})
