"""Event-boundary queue oracle; no wall-clock or generated code."""
from decimal import Decimal
from fractions import Fraction

def delay(c,attempt):
    value=Fraction(c["backoff_base_ticks"]);factor=Fraction(Decimal(str(c["backoff_factor"])));cap=c["max_backoff_ticks"]
    for _ in range(attempt-1):
        if factor>=1 and value>=cap: return cap
        value*=factor
    return round(min(value,Fraction(cap)))
def reference(inp):
    c=inp["config"];tasks=inp["tasks"];limit=c.get("max_ticks");clock=0;running={};ready={i:0 for i in range(len(tasks))}
    results=[dict(task_id=t["task_id"],status="pending",reason="deadline_reached",attempts=[]) for t in tasks]
    def finish(worker):
        index,boundary=running.pop(worker);task=tasks[index];r=results[index];a=r["attempts"][-1];behavior=task.get("behavior",{})
        fail=behavior.get("always_fail") is True or a["attempt"]<=(behavior.get("fail_first_n") or 0)
        a["outcome"]="failure" if fail else "success";a["end_tick"]=boundary
        if not fail: r.update(status="completed",reason=None)
        elif a["attempt"]>c["max_retries"]: r.update(status="dead_lettered",reason="max_retries_exceeded")
        else:
            a["retry_at_tick"]=boundary+delay(c,a["attempt"]);ready[index]=a["retry_at_tick"]
    while ready or running:
        for worker in sorted(list(running)):
            if running[worker][1]==clock: finish(worker)
        if limit is not None and clock>=limit:
            for worker,(index,_) in sorted(running.items()):
                results[index]["attempts"][-1].update(end_tick=limit,outcome="interrupted",retry_at_tick=None)
            running.clear();break
        available=[w for w in range(c["concurrency"]) if w not in running]
        eligible=sorted((i for i,tick in ready.items() if tick<=clock),key=lambda i:(tasks[i]["priority"],i))
        for worker,index in zip(available,eligible):
            ready.pop(index);r=results[index];end=clock+max(1,tasks[index]["duration_ticks"])
            r["attempts"].append(dict(attempt=len(r["attempts"])+1,start_tick=clock,end_tick=end,outcome="success",retry_at_tick=None))
            running[worker]=(index,end)
        if not ready and not running: break
        boundaries=[end for _,end in running.values()]+[tick for tick in ready.values() if tick>clock]
        if limit is not None: boundaries.append(limit)
        assert boundaries,"stalled independent queue oracle"
        clock=min(boundaries)
    pending=sum(r["status"]=="pending" for r in results)
    return dict(results=results,stats=dict(submitted=len(tasks),completed=sum(r["status"]=="completed" for r in results),dead_lettered=sum(r["status"]=="dead_lettered" for r in results),pending=pending,total_attempts=sum(len(r["attempts"]) for r in results),total_ticks=clock,queue_drain_tick=None if pending else clock))
def check_queue(actual,input_data,workdir=None,args=None): assert_report_projection(actual,reference(input_data))

# Assertions for individual functional requirements.
_full_check_queue=check_queue
FR_PROJECTORS={
"FR-01":lambda o:[r["task_id"] for r in o["results"]],
"FR-02":lambda o:[[a["start_tick"] for a in r["attempts"]] for r in o["results"]],
"FR-03":lambda o:[[(a["start_tick"],a["end_tick"]) for a in r["attempts"]] for r in o["results"]],
"FR-04":lambda o:[[a["outcome"] for a in r["attempts"]] for r in o["results"]],
"FR-05":lambda o:[[a["retry_at_tick"] for a in r["attempts"]] for r in o["results"]],
"FR-06":lambda o:[(r["status"],r["reason"],len(r["attempts"])) for r in o["results"]],
"FR-07":lambda o:[(r["status"],r["reason"],r["attempts"]) for r in o["results"]],
"FR-08":lambda o:[r["attempts"] for r in o["results"]],
"FR-09":lambda o:o["stats"],
"FR-10":lambda o:[[a["retry_at_tick"] for a in r["attempts"]] for r in o["results"]]
}
def check_queue(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_queue(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))


from functional_tests.P015.oracle_util import projection_equal,assert_report_projection
