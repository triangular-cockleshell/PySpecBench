"""Functional v2 requirements; no timing threshold or generated-project selftest."""
import copy
import pathlib
import pytest
from functional_tests.shared.case_runner import load_cases
from functional_tests.shared.jsonutil import json_equal
from functional_tests.P022.checks import check_validation

CASES = load_cases(pathlib.Path(__file__).parent / "cases/public_cases.json") + load_cases(pathlib.Path(__file__).parent / "cases/hidden_cases.json")
FRS = ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-05', 'FR-06', 'FR-07', 'FR-08', 'FR-09', 'FR-10']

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
            check_validation(actual, inp, workdir, {"fr": fr})

@pytest.mark.parametrize("case", [c for c in CASES if not c.get("expect_error")], ids=lambda c:c["name"])
def test_equivalent_inputs_repeat(solve,workdir,case):
    first = copy.deepcopy(case["input"])
    second = copy.deepcopy(case["input"])
    assert json_equal(solve(first), solve(second))

@pytest.mark.parametrize("fr", ["FR-01"], ids=["FR-01"])
def test_requirement_structural_limits(solve,workdir,fr):
    # Nesting counts schema/instance root containers as depth one.
    instance=0
    for _ in range(64): instance=[instance]
    inp={"schema":{"type":"array"},"instances":[instance]}
    actual=solve(copy.deepcopy(inp));check_validation(actual,inp,workdir,{"fr":fr})
    with pytest.raises(ValueError): solve({"schema":True,"instances":[[instance]]})
    schema={}
    for _ in range(63): schema={"items":schema}
    inp={"schema":schema,"instances":[[]]}
    check_validation(solve(copy.deepcopy(inp)),inp,workdir,{"fr":fr})
    with pytest.raises(ValueError): solve({"schema":{"items":schema},"instances":[[]]})
    # Positive limits and just-over-limit declarations distinguish bounds from blanket rejection.
    for pattern,value in (("x"*256,"x"*256),("^x{10000}$","x"*10000)):
        inp={"schema":{"pattern":pattern},"instances":[value]}
        check_validation(solve(inp),inp,workdir,{"fr":fr})
    for pattern in ("x"*257,"x{10001}","(x)+","(?=x)x",r"(x)\1","x+?"):
        with pytest.raises(ValueError): solve({"schema":{"pattern":pattern},"instances":["x"]})
    inp={"schema":{"pattern":"^x*$"},"instances":["x"*1048576]}
    check_validation(solve(inp),inp,workdir,{"fr":fr})
    with pytest.raises(ValueError):
        solve({"schema":{"anyOf":[True,{"pattern":"^x*$"}]},"instances":["x"*1048577]})
