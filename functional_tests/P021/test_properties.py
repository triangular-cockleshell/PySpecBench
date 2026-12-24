"""Functional v2 requirements; no timing threshold or generated-project selftest."""
import copy
import pathlib
import pytest
from functional_tests.shared.case_runner import load_cases
from functional_tests.shared.jsonutil import json_equal
from functional_tests.P021.checks import check_index
from functional_tests.P021.checks import public_result_equal

CASES = load_cases(pathlib.Path(__file__).parent / "cases/public_cases.json") + load_cases(pathlib.Path(__file__).parent / "cases/hidden_cases.json")
FRS = ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-05', 'FR-06', 'FR-07', 'FR-08', 'FR-09']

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
            check_index(actual, inp, workdir, {"fr": fr})

@pytest.mark.parametrize("case", [c for c in CASES if not c.get("expect_error")], ids=lambda c:c["name"])
def test_equivalent_inputs_repeat(solve,workdir,case):
    first = copy.deepcopy(case["input"])
    second = copy.deepcopy(case["input"])
    assert json_equal(solve(first), solve(second))

@pytest.mark.parametrize("fr",["FR-06","FR-08"],ids=["FR-06","FR-08"])
def test_snapshot_update_and_no_state_leak(solve,workdir,fr):
    from functional_tests.P021.checks import check_index
    docs=[{"id":"a","title":"red","body":"fox"}]
    added={"id":"b","title":"fox","body":""}
    if fr=="FR-06":
        # Updates start from documents so snapshot restoration/ranking failures are not attributed here.
        update={"operation":"add_document","documents":docs,"document":added}
        out=solve(update);check_index(out,update,workdir,{"fr":fr,"documents":docs})
        query={"operation":"search","snapshot":out["snapshot"],"query":{"text":"fox"}}
        assert sorted(m["id"] for m in solve(query)["matches"])==["a","b"]
        remove={"operation":"delete_document","documents":docs+[added],"document_id":"a"}
        deleted=solve(remove);check_index(deleted,remove,workdir,{"fr":fr,"documents":docs+[added]})
        final=solve({"operation":"search","snapshot":deleted["snapshot"],"query":{"text":"fox"}})
        assert [m["id"] for m in final["matches"]]==["b"]
        with pytest.raises(ValueError):solve({"operation":"add_document","documents":docs,"document":docs[0]})
        with pytest.raises(ValueError):solve({"operation":"delete_document","documents":[added],"document_id":"a"})
        return
    docs=[{"id":"a","title":"red fox","body":"fox","tags":["two words","separate"]}]
    indexed=solve({"operation":"index","documents":docs})
    saved=solve({"operation":"save_snapshot","snapshot":indexed["snapshot"]})
    restored=solve({"operation":"load_snapshot","snapshot":saved["snapshot"]})
    check_index(restored,{"operation":"load_snapshot","snapshot":saved["snapshot"]},workdir,{"fr":fr,"documents":docs})
    for text in ("fox",'"red fox":title','"two words":tags',"words separate:tags"):
        baseline=solve({"operation":"search","documents":docs,"query":{"text":text}})
        after=solve({"operation":"search","snapshot":restored["snapshot"],"documents":[{"id":"ignored","title":None}],"query":{"text":text}})
        # Same-implementation equality proves lossless restoration without a FR-05 score oracle.
        public_result_equal(after,baseline)
    direct=solve({"operation":"add_document","documents":docs,"document":added})
    loaded=solve({"operation":"add_document","snapshot":restored["snapshot"],"document":added})
    expected=solve({"operation":"search","snapshot":direct["snapshot"],"query":{"text":"fox"}})
    report=solve({"operation":"search","snapshot":loaded["snapshot"],"query":{"text":"fox"}})
    public_result_equal(report,expected)
    assert solve({"operation":"search","documents":[],"query":{"text":"fox"}})["total"]==0
    with pytest.raises(ValueError):solve({"operation":"stats","snapshot":restored["snapshot"],"config":{"min_token_length":2}})
