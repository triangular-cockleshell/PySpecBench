"""Independent checks for the task requirements."""
import copy
import json
import re
from pathlib import Path
import pytest
from functional_tests.shared.records import observe as check
from functional_tests.P001.checks import resolution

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
    resolution(actual, case["input"], workdir, {**case.get("args", {}), "fr": requirement})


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


DECLARED_INPUT_PROBES = ('pin-nan', 'pin-infinity', 'roots-not-list', 'registry-name-empty')


def _declared_input_pair(probe):
    control = {'registry': {'app': {'1.0': {'dependencies': []}}, 'unused': {'1.0': {'dependencies': []}}}, 'roots': ['app==1.0'], 'pins': {'app': '1.0'}}
    malformed = copy.deepcopy(control)
    if probe == 'pin-nan':
        malformed['pins']['app'] = float('nan')
    elif probe == 'pin-infinity':
        malformed['pins']['app'] = float('inf')
    elif probe == 'roots-not-list':
        malformed['roots'] = {'package': 'app==1.0'}
    elif probe == 'registry-name-empty':
        malformed['registry'][''] = malformed['registry'].pop('unused')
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


def test_global_preference_mapping_permutation(solve, workdir):
    source=next(c['input'] for c in CASES['FR-08'] if c['name']=='global_vector_not_root_greedy')
    permuted=copy.deepcopy(source)
    permuted['registry']={n:dict(reversed(list(v.items()))) for n,v in reversed(list(source['registry'].items()))}
    first,second=solve(source),solve(permuted)
    for result in (first,second):resolution(result,source,workdir,{'fr':'FR-08'})
    assert first['plan']==second['plan']
