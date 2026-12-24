"""Functional v2 requirements; no timing threshold or generated-project selftest."""
import copy
import pathlib
import hashlib
import json
import pytest
from functional_tests.shared.case_runner import load_cases
from functional_tests.shared.jsonutil import json_equal
from functional_tests.P027.checks import check_store,statistics_view,snapshot_view
from functional_tests.P027.fault_checks import inspect_layout, change_checksum, write_fault, tree_bytes, locate_added_record, read_bytes, read_subject_path, verify_fault_tree,record_descriptor_view

CASES = load_cases(pathlib.Path(__file__).parent / "cases/public_cases.json") + load_cases(pathlib.Path(__file__).parent / "cases/hidden_cases.json")
FRS = ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-07', 'FR-08', 'FR-09', 'FR-10']

@pytest.mark.parametrize("fr", FRS, ids=FRS)
def test_requirement_cases(solve, workdir, fr):
    selected = [c for c in CASES if fr in c.get("requirements", []) or any(fr in d.get("requirements", []) for d in c.get("checks", []))]
    assert selected, "No concrete requirement vector: " + fr
    for index, case in enumerate(selected):
        inp = copy.deepcopy(case["input"])
        if 27 == 27 and "data_dir" in inp:
            inp["data_dir"] = str(workdir / (fr + "_" + str(index)))
        if case.get("expect_error"):
            with pytest.raises(ValueError) as exc:
                solve(inp)
            assert str(exc.value)
            for token in case.get("error_contains", []): assert token.lower() in str(exc.value).lower()
        else:
            actual = solve(inp)
            check_store(actual, inp, workdir, {"fr": fr})

@pytest.mark.parametrize("case", [c for c in CASES if not c.get("expect_error")], ids=lambda c:c["name"])
def test_equivalent_inputs_repeat(solve,workdir,case):
    first = copy.deepcopy(case["input"])
    second = copy.deepcopy(case["input"])
    if 27 == 27:
        first["data_dir"] = str(workdir / "first")
        second["data_dir"] = str(workdir / "second")
    assert json_equal(solve(first), solve(second))


@pytest.mark.parametrize("fr",["FR-01","FR-07","FR-09","FR-10"],ids=["FR-01","FR-07","FR-09","FR-10"])
def test_public_recovery_replay_and_atomic_rollback(solve,workdir,fr):
    directory=str(workdir/"persistent")
    def call(ops):return solve({"data_dir":directory,"operations":ops})
    before=call([{"op":"put","key":"a","value":{"n":None}},{"op":"delete","key":"gone"},{"op":"stats"},{"op":"export"}])
    if fr=="FR-01":
        recovered=call([{"op":"reopen"},{"op":"get","key":"a"}])
        assert json_equal(recovered["results"][-1]["value"],{"n":None})
        file=workdir/"regular-file";file.write_text("not directory")
        with pytest.raises(ValueError):solve({"data_dir":str(file),"operations":[]})
    elif fr=="FR-10":
        with pytest.raises(ValueError):call([{"op":"batch_put","pairs":[{"key":"new","value":1},{"key":"a","value":None}]}])
        after=call([{"op":"reopen"},{"op":"stats"},{"op":"get","key":"new"},{"op":"export"}])
        assert json_equal(statistics_view(after["results"][1]["stats"]),statistics_view(before["results"][-2]["stats"]))
        assert json_equal(after["results"][2],{"op":"get","key":"new","found":False,"deleted":False,"value":None})
        assert json_equal(snapshot_view(after["results"][-1]["snapshot"]),snapshot_view(before["results"][-1]["snapshot"]))
    elif fr=="FR-07":
        compact=call([{"op":"compact"},{"op":"compact"},{"op":"close"},{"op":"reopen"},{"op":"get","key":"gone"},{"op":"stats"},{"op":"export"}])
        assert compact["results"][4]["deleted"] is True
        assert compact["results"][5]["stats"]["total_records"]==1 and compact["results"][5]["stats"]["tombstones"]==0
        assert json_equal(snapshot_view(compact["results"][-1]["snapshot"]),snapshot_view(before["results"][-1]["snapshot"]))
    else:
        snapshot=before["results"][-1]["snapshot"]
        again=call([{"op":"reopen"},{"op":"export"}]);assert json_equal(snapshot_view(again["results"][-1]["snapshot"]),snapshot_view(snapshot))
        replay=solve({"data_dir":str(workdir/"replay"),"operations":[{"op":"put",**e} for e in snapshot["entries"]]+[{"op":"reopen"},{"op":"export"}]})
        assert json_equal(snapshot_view(replay["results"][-1]["snapshot"]),snapshot_view(snapshot))

@pytest.mark.parametrize("compression",[False,True],ids=["plain","compressed"])
def test_export_checksum_covers_canonical_user_values(solve,workdir,compression):
    directory=str(workdir/"export-digest")
    def call(ops):
        return solve({"data_dir":directory,"options":{"compression":compression},"operations":ops})["results"][-1]["snapshot"]
    empty=call([{"op":"export"}])
    assert empty["entries"]==[]
    assert empty["checksum"]=="4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    expected=[{"key":"a","value":{"z":[1,False,None],"é":"保留"}}, {"key":"β","value":2}]
    snapshot=call([{"op":"put","key":"β","value":2},{"op":"put","key":"gone","value":3},
                   {"op":"put","key":"a","value":expected[0]["value"]},{"op":"delete","key":"gone"},{"op":"export"}])
    assert json_equal(snapshot["entries"],expected)
    canonical=json.dumps(snapshot["entries"],sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    assert snapshot["checksum"]==hashlib.sha256(canonical).hexdigest()
    restored=call([{"op":"reopen"},{"op":"export"}])
    assert json_equal(snapshot_view(restored),snapshot_view(snapshot))
    changed=call([{"op":"put","key":"β","value":True},{"op":"export"}])
    expected[1]["value"]=True
    canonical=json.dumps(changed["entries"],sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    assert json_equal(changed["entries"],expected)
    assert changed["checksum"]==hashlib.sha256(canonical).hexdigest() and changed["checksum"]!=snapshot["checksum"]


PREFIX_OPERATIONS = [
    {"op":"put","key":"a","value":{"before":1}},
    {"op":"put","key":"keep","value":[None,True,"prefix"]},
    {"op":"delete","key":"gone"},
]
FINAL_MUTATIONS = {
    "put": {"op":"put","key":"a","value":{"after":2}},
    "delete": {"op":"delete","key":"a"},
    "batch": {"op":"batch_put","pairs":[{"key":"a","value":{"after":3}},{"key":"new","value":[1,None,True]}]},
}
PREFIX_ENTRIES = [{"key":"a","value":{"before":1}}, {"key":"keep","value":[None,True,"prefix"]}]


def _call(solve, directory, compression, operations):
    return solve({"data_dir":str(directory),"options":{"compression":compression},"operations":copy.deepcopy(operations)})


def _physical(solve, directory, compression):
    report = _call(solve,directory,compression,[{"op":"stats"},{"op":"inspect_storage"}])
    assert len(report["results"]) == 2
    stats = report["results"][0]["stats"]
    storage = report["results"][1]["storage"]
    return inspect_layout(storage,directory,stats)


@pytest.mark.parametrize("compression",[False,True],ids=["plain","compressed"])
def test_storage_inspection_is_read_only(solve,subject_session,workdir,compression):
    directory = workdir / "inspection"
    _call(solve,directory,compression,PREFIX_OPERATIONS)
    subject_session.close()
    before = tree_bytes(directory)
    first = _physical(solve,directory,compression)
    second = _physical(solve,directory,compression)
    assert first and len(first) == 3, "all physical records must be inspectable"
    assert json_equal([record_descriptor_view(e["record"]) for e in first],[record_descriptor_view(e["record"]) for e in second])
    subject_session.close()
    assert tree_bytes(directory) == before, "inspection must not change any store bytes"
    recovered = _call(solve,directory,compression,[{"op":"get","key":"a"},{"op":"get","key":"gone"}])
    assert json_equal(recovered["results"],[{"op":"get","key":"a","found":True,"deleted":False,"value":{"before":1}},{"op":"get","key":"gone","found":False,"deleted":True,"value":None}])


@pytest.mark.parametrize("compression",[False,True],ids=["plain","compressed"])
def test_empty_storage_inspection(solve,subject_session,workdir,compression):
    directory = workdir / "empty-inspection"
    empty = _call(solve,directory,compression,[])
    assert empty["summary"]["live_keys"] == 0
    subject_session.close()
    before = tree_bytes(directory)
    assert _physical(solve,directory,compression) == [], "an empty store must report no physical records"
    subject_session.close()
    assert tree_bytes(directory) == before, "empty-store inspection must not append or rewrite files"


@pytest.mark.parametrize("compression",[False,True],ids=["plain","compressed"])
@pytest.mark.parametrize("mutation",["put","delete","batch"])
@pytest.mark.parametrize("position",["prefix-0","prefix-1","prefix-2","final"])
def test_complete_record_checksum_corruption(solve,subject_session,workdir,compression,mutation,position):
    directory = workdir / "integrity"
    _call(solve,directory,compression,PREFIX_OPERATIONS)
    before = _physical(solve,directory,compression)
    assert before, "a nonempty prefix must expose complete records"
    _call(solve,directory,compression,[FINAL_MUTATIONS[mutation]])
    after = _physical(solve,directory,compression)
    final = locate_added_record(before,after)
    target = final if position == "final" else before[int(position[-1])]
    # The current complete file can include a newly appended final record.
    target = next(e for e in after if str(e["path"]) == str(target["path"]) and e["record"]["offset"] == target["record"]["offset"])
    subject_session.close()
    original_tree = tree_bytes(directory)
    assert read_subject_path(target["path"]) == target["data"], "fault precondition changed after process shutdown"
    changed = change_checksum(target)
    write_fault(target["path"],changed)
    expected_tree = dict(original_tree)
    expected_tree[target["path"].relative_to(directory).as_posix()] = changed
    verify_fault_tree(directory,expected_tree)
    with pytest.raises(ValueError) as exc:
        _call(solve,directory,compression,[{"op":"reopen"}])
    message = str(exc.value)
    assert target["path"].name in message and "checksum" in message.lower(), "intact bad checksum must name its segment and checksum cause"
    subject_session.close()
    assert read_subject_path(target["path"]) == changed, "a complete corrupt record must not be discarded or silently repaired"


@pytest.mark.parametrize("compression",[False,True],ids=["plain","compressed"])
@pytest.mark.parametrize("mutation",["put","delete","batch"])
@pytest.mark.parametrize("cut",["incomplete","boundary"])
def test_incomplete_final_record_recovery(solve,subject_session,workdir,compression,mutation,cut):
    directory = workdir / "tail"
    _call(solve,directory,compression,PREFIX_OPERATIONS)
    before = _physical(solve,directory,compression)
    assert len(before) == 3, "prefix must expose all acknowledged physical records"
    _call(solve,directory,compression,[FINAL_MUTATIONS[mutation]])
    after = _physical(solve,directory,compression)
    final = locate_added_record(before,after)
    record = final["record"]
    point = record["offset"] if cut == "boundary" else record["offset"]+record["length"]-1
    if cut == "incomplete": assert record["offset"] < point < len(final["data"])
    subject_session.close()
    original_tree = tree_bytes(directory)
    assert read_subject_path(final["path"]) == final["data"], "fault precondition changed after process shutdown"
    prefix = final["data"][:point]
    write_fault(final["path"],prefix)
    expected_tree = dict(original_tree)
    expected_tree[final["path"].relative_to(directory).as_posix()] = prefix
    verify_fault_tree(directory,expected_tree)
    recovered = _call(solve,directory,compression,[{"op":"reopen"},{"op":"export"},{"op":"get","key":"gone"},{"op":"get","key":"new"},{"op":"stats"}])
    assert json_equal(recovered["results"][1]["snapshot"]["entries"],PREFIX_ENTRIES), "tail recovery lost a complete prefix or partially applied the final mutation"
    assert json_equal(recovered["results"][2],{"op":"get","key":"gone","found":False,"deleted":True,"value":None}), "prefix deletion identity was lost"
    assert json_equal(recovered["results"][3],{"op":"get","key":"new","found":False,"deleted":False,"value":None}), "partial final batch became visible"
    assert recovered["results"][4]["stats"]["total_records"] == 3
    assert len(_physical(solve,directory,compression)) == 3
    _call(solve,directory,compression,[{"op":"put","key":"later","value":"valid-after-recovery"}])
    subject_session.close()
    again = _call(solve,directory,compression,[{"op":"get","key":"later"},{"op":"export"},{"op":"stats"}])
    assert json_equal(again["results"][0],{"op":"get","key":"later","found":True,"deleted":False,"value":"valid-after-recovery"})
    assert json_equal(again["results"][1]["snapshot"]["entries"],sorted(PREFIX_ENTRIES+[{"key":"later","value":"valid-after-recovery"}],key=lambda e:e["key"]))
    assert again["results"][2]["stats"]["total_records"] == 4


@pytest.mark.parametrize("compression",[False,True],ids=["plain","compressed"])
def test_inspection_after_compaction(solve,subject_session,workdir,compression):
    directory = workdir / "compacted"
    _call(solve,directory,compression,PREFIX_OPERATIONS+[{"op":"put","key":"a","value":9},{"op":"compact"}])
    evidence = _physical(solve,directory,compression)
    assert len(evidence) == 2, "inspection must describe only compacted active records"
    subject_session.close()
    again = _call(solve,directory,compression,[{"op":"get","key":"gone"},{"op":"export"}])
    assert again["results"][0]["deleted"] is True
    assert json_equal(again["results"][1]["snapshot"]["entries"],[{"key":"a","value":9},{"key":"keep","value":[None,True,"prefix"]}])
    assert len(_physical(solve,directory,compression)) == 2
