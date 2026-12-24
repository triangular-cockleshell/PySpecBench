"""Typed JSON equality for private tuple projections used by independent oracles."""
from functional_tests.shared.jsonutil import json_equal
import importlib
from pathlib import Path
from functional_tests.shared.case_runner import load_cases,assert_result_matches

def projection_equal(actual,expected):
    def normalize(value):
        if type(value) in (tuple,list): return [normalize(x) for x in value]
        if type(value) is dict: return {k:normalize(x) for k,x in value.items()}
        return value
    return json_equal(normalize(actual),normalize(expected))


def assert_report_projection(actual, expected):
    """Allow report extensions, while keeping arrays and scalar types exact.

    Use only for task-owned reports. User-supplied JSON values must continue to
    use projection_equal/json_equal, which also rejects extra object members.
    """
    from functional_tests.shared.jsonutil import assert_matches
    def normalize(value):
        if type(value) in (tuple, list): return [normalize(x) for x in value]
        if type(value) is dict: return {k: normalize(x) for k, x in value.items()}
        return value
    assert_matches(normalize(actual), normalize(expected))

def audit_report_boundary(task, inp, output, checker, requirements, report_paths, mutants, workdir=None):
    """Trusted controls: legal extensions pass, known-field/user-value faults fail."""
    import copy
    validate=importlib.import_module("functional_tests."+task+".contracts").validate_output
    workdir=Path.cwd() if workdir is None else workdir
    validate(output,inp,workdir)
    extended=copy.deepcopy(output)
    for path in report_paths:
        cursor=extended
        for key in path: cursor=cursor[key]
        cursor["vendor_extension"]={"allowed":True,"integer":10**400}
    validate(extended,inp,workdir)
    count=0
    for fr in [None]+list(requirements):
        checker(copy.deepcopy(extended),copy.deepcopy(inp),workdir,{"fr":fr} if fr else {})
        count+=1
    for mutate,frs in mutants:
        bad=copy.deepcopy(output);mutate(bad)
        for fr in frs:
            try: checker(copy.deepcopy(bad),copy.deepcopy(inp),workdir,{"fr":fr} if fr else {})
            except AssertionError: count+=1
            else: raise AssertionError(task+": bad known field/user value escaped "+str(fr))
    return count

def audit_repeat_type_sensitivity(task_num):
    """Unit-check repeat comparison itself; task report contracts are tested separately."""
    import copy
    module=importlib.import_module(f"functional_tests.P{task_num:03}.test_properties")
    case=next(c for c in module.CASES if not c.get("expect_error"))
    stable={"vendor_extension":{"probe":True}}
    module.test_equivalent_inputs_repeat(lambda _:copy.deepcopy(stable),Path.cwd(),case)
    calls=0
    def alternating(_):
        nonlocal calls
        calls+=1
        return {"vendor_extension":{"probe":True if calls==1 else 1}}
    try: module.test_equivalent_inputs_repeat(alternating,Path.cwd(),case)
    except AssertionError: pass
    else: raise AssertionError("repeat comparison treated boolean True as numeric 1")
    return 2

def audit_frozen_goldens(task_num):
    """Compare frozen positive subset goldens against trusted pure, in-memory models."""
    task=f"P{task_num:03}"
    directory=Path(__file__).parent.parent/task/"cases"
    module=importlib.import_module("functional_tests."+task+".checks")
    count=0
    for filename in ("public_cases.json","hidden_cases.json"):
        for case in load_cases(directory/filename):
            if case.get("expect_error") or not case.get("expected"): continue
            inp=case["input"]
            if task_num==22:
                actual={"results":[]}
                for value in inp["instances"]:
                    errors=module.errors(inp["schema"],value)
                    if inp.get("mode","all_errors")=="first_error": errors=errors[:1]
                    actual["results"].append({"valid":not errors,"errors":[{"path":module.pointer(p),"keyword":k} for p,k in errors]})
            elif task_num==27:
                # This model has no filesystem or checksum representation; those goldens stay semantic.
                values={};deleted=set();records=tombstones=0;results=[]
                for op in inp["operations"]:
                    kind=op["op"];r={"op":kind}
                    if kind=="put":
                        values[op["key"]]=op["value"];deleted.discard(op["key"]);records+=1;r["key"]=op["key"]
                    elif kind=="delete":
                        values.pop(op["key"],None);deleted.add(op["key"]);records+=1;tombstones+=1;r["key"]=op["key"]
                    elif kind=="batch_put":
                        records+=1
                        for pair in op["pairs"]: values[pair["key"]]=pair["value"];deleted.discard(pair["key"])
                    elif kind=="compact": records=len(values);tombstones=0
                    elif kind=="get":
                        key=op["key"];r.update(key=key,found=key in values,deleted=key in deleted,value=values.get(key))
                    elif kind=="stats": r["stats"]={"total_records":records,"live_keys":len(values),"tombstones":tombstones}
                    elif kind=="export":
                        import hashlib,json
                        entries=[{"key":key,"value":values[key]} for key in sorted(values)]
                        encoded=json.dumps(entries,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
                        r["snapshot"]={"entries":entries,"checksum":hashlib.sha256(encoded).hexdigest()}
                    results.append(r)
                actual={"results":results,"summary":{"operations":len(results),"live_keys":len(values)}}
            else:
                actual=module.reference(inp)
                if task_num==21 and inp["operation"] in ("search","stats"): actual["snapshot"]=None
            try: assert_result_matches(actual,case["expected"])
            except AssertionError as exc: raise AssertionError(task+":"+case["name"]+": "+str(exc)) from exc
            count+=1
    return count
