"""Public-operation oracle; storage layout/checksum bytes remain implementation-defined."""
import pathlib
import hashlib
import json
from functional_tests.shared.case_runner import safe_path,subject_path
from functional_tests.shared.jsonutil import json_equal
from functional_tests.P015.oracle_util import projection_equal,assert_report_projection
from functional_tests.P027.fault_checks import inspect_layout, change_checksum, locate_added_record

def snapshot_checksum(entries):
    """The v2.2 export digest covers the complete canonical entries array only."""
    raw=json.dumps(entries,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def check_snapshot(snapshot, values):
    expected=[dict(key=k,value=values[k]) for k in sorted(values)]
    assert json_equal(snapshot["entries"],expected), "export must preserve all live values in key order"
    assert snapshot["checksum"]==snapshot_checksum(snapshot["entries"]), "export checksum must cover the full canonical entries"

def snapshot_view(snapshot):
    return {"entries":snapshot["entries"],"checksum":snapshot["checksum"]}

def statistics_view(stats):
    return {**{k:stats[k] for k in ("total_records","live_keys","tombstones")},
            "segments":[{k:s[k] for k in ("path","records","bytes")} for s in stats["segments"]]}

def store_directory(input_data,workdir):
    """Only inspect the evaluator-controlled directory, never a reported external path."""
    directory=pathlib.Path(input_data["data_dir"])
    root=pathlib.Path(workdir or pathlib.Path.cwd()).resolve()
    absolute=directory.absolute()
    assert absolute.is_relative_to(root), "store directory must be inside workdir"
    return safe_path(root,absolute.relative_to(root).as_posix())

def check_store(actual,input_data,workdir=None,args=None):
    args=args or {};values=dict(args.get("initial_values",{}));deleted=set(args.get("initial_deleted",[]));records=args.get("initial_records",0);tombstones=args.get("initial_tombstones",0)
    for op,r in zip(input_data["operations"],actual["results"]):
        kind=op["op"]
        if kind=="put": values[op["key"]]=op["value"];deleted.discard(op["key"]);records+=1;assert r["key"]==op["key"]
        elif kind=="delete": values.pop(op["key"],None);deleted.add(op["key"]);records+=1;tombstones+=1;assert r["key"]==op["key"]
        elif kind=="batch_put":
            records+=1
            for pair in op["pairs"]: values[pair["key"]]=pair["value"];deleted.discard(pair["key"])
        elif kind=="compact": records=len(values);tombstones=0
        elif kind=="get":
            key=op["key"];assert r==dict(op="get",key=key,found=key in values,deleted=key in deleted,value=values.get(key))
        elif kind=="stats":
            assert json_equal({k:r["stats"][k] for k in ("total_records","live_keys","tombstones")},dict(total_records=records,live_keys=len(values),tombstones=tombstones))
        elif kind=="export":
            check_snapshot(r["snapshot"],values)
    assert_report_projection(actual["summary"],dict(operations=len(input_data["operations"]),live_keys=len(values)))
    directory=store_directory(input_data,workdir)
    assert directory.is_dir()
    # Only inspect final stats if no later mutating op invalidates its physical view.
    stats=[(i,r["stats"]) for i,r in enumerate(actual["results"]) if r["op"]=="stats"]
    if stats:
        index,final=stats[-1]
        if not any(o["op"] in ("put","delete","batch_put","compact") for o in input_data["operations"][index+1:]):
            for seg in final["segments"]:
                p=subject_path(directory,seg["path"])
                assert p.is_file() and p.stat().st_size==seg["bytes"]

_full_store=check_store
def check_store(actual,input_data,workdir=None,args=None):
    args=args or {};fr=args.get("fr")
    if fr is None: return _full_store(actual,input_data,workdir,args)
    if fr in ("FR-05","FR-06"): raise AssertionError("FR-05/FR-06 use controlled physical-fault properties, not clean-operation case proxies")
    values=dict(args.get("initial_values",{}));deleted=set(args.get("initial_deleted",[]));records=args.get("initial_records",0);tombs=args.get("initial_tombstones",0)
    for op,r in zip(input_data["operations"],actual["results"]):
        kind=op["op"]
        if kind=="put": values[op["key"]]=op["value"];deleted.discard(op["key"]);records+=1
        elif kind=="delete": values.pop(op["key"],None);deleted.add(op["key"]);records+=1;tombs+=1
        elif kind=="batch_put":
            records+=1
            for pair in op["pairs"]: values[pair["key"]]=pair["value"];deleted.discard(pair["key"])
        elif kind=="compact": records=len(values);tombs=0
        if fr=="FR-02" and kind=="get" and op["key"] in values:
            assert r["found"] is True, "latest acknowledged put must be visible"
            assert json_equal(r["value"],values[op["key"]]), "latest put value must win"
        elif fr=="FR-03" and kind=="get": assert projection_equal((r["key"],r["found"],r["deleted"],r["value"]),(op["key"],op["key"] in values,op["key"] in deleted,values.get(op["key"])))
        elif fr=="FR-04" and kind=="get": assert r["deleted"] is (op["key"] in deleted)
        elif fr=="FR-07" and kind in ("get","export","stats"):
            if kind=="get": assert projection_equal((r["deleted"],r["found"],r["value"]),(op["key"] in deleted,op["key"] in values,values.get(op["key"])))
            elif kind=="export": assert json_equal(r["snapshot"]["entries"],[dict(key=k,value=values[k]) for k in sorted(values)])
            else: assert r["stats"]["total_records"]==records and r["stats"]["tombstones"]==tombs
        elif fr=="FR-08" and kind=="stats":
            assert json_equal({k:r["stats"][k] for k in ("total_records","live_keys","tombstones")},dict(total_records=records,live_keys=len(values),tombstones=tombs))
        elif fr=="FR-09" and kind=="export": check_snapshot(r["snapshot"],values)
        elif fr=="FR-10" and kind in ("get","stats"):
            if kind=="get": assert json_equal(r["value"],values.get(op["key"])) and r["found"] is (op["key"] in values)
            else: assert r["stats"]["total_records"]==records
    if fr=="FR-01": assert store_directory(input_data,workdir).is_dir() and actual["summary"]["live_keys"]==len(values) and actual["summary"]["operations"]==len(input_data["operations"])


    if fr=="FR-08":
        stats=[(i,r["stats"]) for i,r in enumerate(actual["results"]) if r["op"]=="stats"]
        if stats:
            index,last=stats[-1]
            if not any(o["op"] in ("put","delete","batch_put","compact") for o in input_data["operations"][index+1:]):
                assert last["total_records"]==sum(s["records"] for s in last["segments"])
                assert [s["path"] for s in last["segments"]]==sorted(s["path"] for s in last["segments"])
                for segment in last["segments"]:
                    assert pathlib.PureWindowsPath(segment["path"]).name==segment["path"] and "/" not in segment["path"], "segment path must be a basename"
                    path=subject_path(store_directory(input_data,workdir),segment["path"])
                    assert path.is_file() and path.stat().st_size==segment["bytes"]
