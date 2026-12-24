"""Functional v2 requirements; no timing threshold or generated-project selftest."""
import copy
import pathlib
import pytest
from functional_tests.shared.case_runner import load_cases
from functional_tests.shared.jsonutil import json_equal
from functional_tests.P018.checks import check_generation

CASES = load_cases(pathlib.Path(__file__).parent / "cases/public_cases.json") + load_cases(pathlib.Path(__file__).parent / "cases/hidden_cases.json")
FRS = ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-05', 'FR-06', 'FR-07', 'FR-08', 'FR-10']

@pytest.mark.parametrize("fr", FRS, ids=FRS)
def test_requirement_cases(solve, workdir, fr):
    selected = [c for c in CASES if fr in c.get("requirements", []) or any(fr in d.get("requirements", []) for d in c.get("checks", []))]
    assert selected, "No concrete requirement vector: " + fr
    for index, case in enumerate(selected):
        inp = copy.deepcopy(case["input"])
        if case.get("expect_error"):
            with pytest.raises(ValueError) as exc:
                solve(inp)
            assert str(exc.value)
            for token in case.get("error_contains", []): assert token.lower() in str(exc.value).lower()
        else:
            actual = solve(inp)
            check_generation(actual, inp, workdir, {"fr": fr})

@pytest.mark.parametrize("case", [c for c in CASES if not c.get("expect_error")], ids=lambda c:c["name"])
def test_equivalent_inputs_repeat(solve,workdir,case):
    first = copy.deepcopy(case["input"])
    second = copy.deepcopy(case["input"])
    assert json_equal(solve(first), solve(second))

@pytest.mark.parametrize("fr", ["FR-06","FR-09"], ids=["FR-06","FR-09"])
def test_requirement_repeatability(solve,workdir,fr):
    inp={"fields":[{"name":"a","type":"enum","enum":["a","b","c"]},{"name":"b","type":"boolean"}],"options":{"combination_mode":True,"max_rows":3,"seed":7}}
    first=solve(copy.deepcopy(inp));second=solve(copy.deepcopy(inp))
    assert json_equal(first, second)
