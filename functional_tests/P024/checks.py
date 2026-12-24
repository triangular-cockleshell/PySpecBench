"""Parallel DAG wave/batch and explicit-output-reference oracle."""
import yaml
from functional_tests.P016.checks import equal

def workflow(inp): return inp.get("workflow") if inp.get("workflow") is not None else yaml.safe_load(inp["workflow_yaml"])
def gate(c,outputs,gated):
    missing=set()
    def value(x):
        if isinstance(x,dict) and set(x)=={"literal"}: return x["literal"]
        if isinstance(x,dict) and set(x)=={"ref"}:
            r=x["ref"];path=r["path"];v=outputs.get(r["step_id"]);present=r["step_id"] in outputs
            for p in path:
                if not present: break
                if type(p) is int and type(v) is list and 0<=p<len(v): v=v[p]
                elif type(p) is str and type(v) is dict and p in v: v=v[p]
                else: present=False
            if not present:
                pointer="".join("/"+str(p).replace("~","~0").replace("/","~1") for p in path)
                missing.add((gated,r["step_id"],pointer))
            return v if present else None
        return x
    def evaluate(x):
        if type(x) is bool: return x
        op=x["op"]
        if op in ("and","or"):
            values=[evaluate(y) for y in x["operands"]]
            return all(values) if op=="and" else any(values)
        if op=="not":
            y=x.get("operand",x.get("operands",[None])[0]);return not evaluate(y)
        a,b=value(x["left"]),value(x["right"])
        if op=="eq": return equal(a,b)
        if op=="neq": return not equal(a,b)
        if op in ("gt","gte","lt","lte"):
            compatible=(type(a) in (int,float) and type(b) in (int,float)) or (type(a) is str and type(b) is str)
            return compatible and {"gt":lambda:a>b,"gte":lambda:a>=b,"lt":lambda:a<b,"lte":lambda:a<=b}[op]()
        if type(a) is str and type(b) is str: return b in a
        if type(a) is list: return any(equal(y,b) for y in a)
        if type(a) is dict and type(b) is str: return b in a
        return False
    result=evaluate(c)
    return bool(result) and not missing,missing
def reference(inp):
    wf=workflow(inp);steps=wf["steps"];defs={s["id"]:s for s in steps};order=sorted(defs)
    state={k:dict(id=k,status=None,reason=None,condition_result=None,attempts=0,start_tick=None,end_tick=None) for k in defs}
    running={};retry={};outputs={};log=[];warnings=set();tick=0;aborted=False
    def emit(k,event,detail): log.append(dict(tick=tick,step_id=k,event=event,detail=detail))
    def complete(ids):
        nonlocal aborted
        for k in sorted(ids):
            running.pop(k);s=defs[k];r=state[k];a=r["attempts"];b=s.get("behavior",{})
            fail=b.get("always_fail") is True or a<=(b.get("fail_first_attempts") or 0)
            if fail:
                emit(k,"attempt_failed","attempt:"+str(a))
                if a<=s.get("retries",0):
                    retry[k]=tick+min(2**(a-1),32);emit(k,"retrying","retry_at:"+str(retry[k]))
                else:
                    r.update(status="failed",reason="retries_exhausted",end_tick=tick)
                    emit(k,"failed","retries_exhausted")
                    if s.get("on_failure","fail_workflow")=="fail_workflow": aborted=True
            else:
                r.update(status="succeeded",end_tick=tick);outputs[k]=s.get("output");emit(k,"succeeded","attempt:"+str(a))
        if aborted:
            for k in order:
                r=state[k]
                if r["status"] is None:
                    r.update(status="skipped",reason="workflow_aborted",end_tick=tick if r["start_tick"] is not None else None)
                    emit(k,"skipped","workflow_aborted")
            running.clear();retry.clear()
    while True:
        due=[k for k,t in running.items() if t==tick]
        if due: complete(due)
        if aborted: break
        # Waves: resolve newly terminal gates and start all ready steps in id order.
        while True:
            zero=[];progress=False
            for k in order:
                r=state[k];s=defs[k]
                if r["status"] is not None or k in running: continue
                if k in retry:
                    if retry[k]>tick: continue
                    retry.pop(k)
                elif r["attempts"]:
                    continue
                else:
                    deps=s.get("depends_on",[])
                    if any(state[d]["status"] is None for d in deps): continue
                    bad=sorted(d for d in deps if state[d]["status"]!="succeeded")
                    if bad:
                        r.update(status="skipped",reason="dependency:"+bad[0]);emit(k,"skipped",r["reason"]);progress=True;continue
                    answer,missing=gate(s.get("condition",True),outputs,k);warnings.update(missing);r["condition_result"]=answer
                    if not answer:
                        r.update(status="skipped",reason="condition_false");emit(k,"skipped","condition_false");progress=True;continue
                if r["start_tick"] is None: r["start_tick"]=tick
                r["attempts"]+=1;running[k]=tick+s.get("duration_ticks",1);emit(k,"started","attempt:"+str(r["attempts"]));progress=True
                if running[k]==tick: zero.append(k)
            if zero:
                complete(zero)
                if aborted: break
            if not progress: break
        if aborted or all(r["status"] is not None for r in state.values()): break
        boundaries=list(running.values())+list(retry.values())
        assert boundaries,"stalled DAG oracle"
        tick=min(boundaries)
    status="failed" if any(r["status"]=="failed" for r in state.values()) else "completed"
    records=[state[s["id"]] for s in steps]
    report=None
    if inp.get("options",{}).get("render_report",False):
        report="\n".join(["Workflow "+wf.get("name","")+": "+status,"Total ticks: "+str(tick)]+[r["id"]+": "+r["status"] for r in records])
    ordered_warnings=["missing_ref:"+gated+":"+referenced+":"+pointer for gated,referenced,pointer in sorted(warnings)]
    return dict(status=status,total_ticks=tick,steps=records,results=outputs,log=log,warnings=ordered_warnings,report=report)
def check_workflow(actual,input_data,workdir=None,args=None):
    expected=reference(input_data)
    assert json_equal(actual["results"],expected["results"])
    assert_report_projection(actual,{k:v for k,v in expected.items() if k!="results"})

# Assertions for individual functional requirements.
_full_check_workflow=check_workflow
FR_PROJECTORS={
"FR-01":lambda o:[s["id"] for s in o["steps"]],
"FR-02":lambda o:[s["id"] for s in o["steps"]],
"FR-03":lambda o:[(s["start_tick"],s["end_tick"]) for s in o["steps"]],
"FR-04":lambda o:([s["condition_result"] for s in o["steps"]],o["warnings"]),
"FR-05":lambda o:[(s["id"],s["status"],s["reason"]) for s in o["steps"] if s["condition_result"] is False],
"FR-06":lambda o:(o["results"],[s["attempts"] for s in o["steps"]]),
"FR-07":lambda o:[e for e in o["log"] if e["event"] in ("started","attempt_failed","retrying")],
"FR-08":lambda o:[(s["status"],s["reason"],s["end_tick"]) for s in o["steps"]],
"FR-09":lambda o:o["log"],
"FR-10":lambda o:(o["steps"],o["results"],o["status"],o["total_ticks"],o["report"])
}
def check_workflow(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_workflow(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    if fr=="FR-06":
        assert json_equal(actual["results"],expected["results"])
        assert projection_equal([s["attempts"] for s in actual["steps"]],[s["attempts"] for s in expected["steps"]])
    elif fr=="FR-10":
        assert json_equal(actual["results"],expected["results"])
        assert_report_projection((actual["steps"],actual["status"],actual["total_ticks"],actual["report"]),
                                 (expected["steps"],expected["status"],expected["total_ticks"],expected["report"]))
    else: assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))

from functional_tests.P015.oracle_util import projection_equal,assert_report_projection
from functional_tests.shared.jsonutil import json_equal
