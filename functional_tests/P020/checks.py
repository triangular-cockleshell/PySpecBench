"""Tick simulator with exact decimal quota and half-even arithmetic."""
from decimal import Decimal,localcontext
from fractions import Fraction

def rnd(x,places):
    return float(round(Fraction(x),places))
def reference(inp):
    c=inp["config"];horizon=c["ticks"];pool=c["resources_per_tick"];threshold=c.get("starvation_threshold_ticks",0);ttl=c.get("job_ttl_ticks")
    tenants=sorted(inp["tenants"],key=lambda t:t["tenant_id"]);bytenant={t["tenant_id"]:t for t in tenants};jobs=inp["jobs"]
    state={j["job_id"]:dict(total=0,start=None,end=None,expired=None) for j in jobs};ledger=[]
    for tick in range(horizon):
        active={}
        for j in jobs:
            s=state[j["job_id"]]
            if j["submit_tick"]>tick or s["end"] is not None or s["expired"] is not None: continue
            if s["start"] is None and ttl is not None and tick-j["submit_tick"]>ttl:
                s["expired"]=tick;continue
            active.setdefault(j["tenant_id"],[]).append(j)
        for group in active.values(): group.sort(key=lambda j:(j["submit_tick"],j["job_id"]))
        order=sorted(active,key=lambda k:(bytenant[k].get("priority",0),k)) if c["policy"]=="strict_priority" else sorted(active)
        quotas={}
        if c["policy"]=="fair_share" and order:
            quotas={k:pool//len(order)+(i<pool%len(order)) for i,k in enumerate(order)}
        if c["policy"]=="weighted_fair" and order:
            weights={k:Fraction(Decimal(str(bytenant[k].get("weight",1)))) for k in order};total=sum(weights.values())
            raw={k:pool*weights[k]/total for k in order};quotas={k:int(raw[k]) for k in order}
            leftovers=pool-sum(quotas.values())
            for k in sorted(order,key=lambda k:(-(raw[k]-quotas[k]),k))[:leftovers]: quotas[k]+=1
        allocations=[];spent=0
        for k in order:
            budget=pool-spent if c["policy"]=="strict_priority" else quotas[k]
            for j in active[k]:
                s=state[j["job_id"]];amount=min(budget,j["demand_per_tick"],j["duration_ticks"]*j["demand_per_tick"]-s["total"])
                if amount<=0: continue
                budget-=amount;spent+=amount;s["total"]+=amount
                if s["start"] is None: s["start"]=tick
                if s["total"]==j["duration_ticks"]*j["demand_per_tick"]: s["end"]=tick
                allocations.append(dict(job_id=j["job_id"],tenant_id=k,allocated_units=amount,cumulative_units=s["total"]))
        ledger.append(dict(tick=tick,allocations=allocations,unallocated_units=pool-spent))
    results=[]
    for j in jobs:
        s=state[j["job_id"]];deadline=j.get("deadline_tick")
        status="expired_ttl" if s["expired"] is not None else "completed" if s["end"] is not None and (deadline is None or s["end"]<=deadline) else "failed_deadline" if deadline is not None and deadline<horizon else "queued"
        wait=None if s["start"] is None else s["start"]-j["submit_tick"]
        elapsed=(s["expired"] if s["expired"] is not None else horizon)-j["submit_tick"] if wait is None else wait
        reason={"completed":None,"failed_deadline":"deadline_missed","queued":"horizon_ended","expired_ttl":"ttl_exceeded"}[status]
        results.append(dict(job_id=j["job_id"],status=status,start_tick=s["start"],completion_tick=s["end"],total_allocated=s["total"],wait_ticks=wait,starvation=elapsed>=threshold,reason=reason))
    allocations={k:sum(state[j["job_id"]]["total"] for j in jobs if j["tenant_id"]==k) for k in bytenant};total=sum(allocations.values());stats=[]
    for t in tenants:
        k=t["tenant_id"];group=[r for r,j in zip(results,jobs) if j["tenant_id"]==k];waits=[r["wait_ticks"] for r in group if r["wait_ticks"] is not None]
        stats.append(dict(tenant_id=k,jobs_submitted=len(group),jobs_completed=sum(r["status"]=="completed" for r in group),total_allocated=allocations[k],avg_wait_ticks=rnd(Fraction(sum(waits),len(waits)),2) if waits else None,allocated_share=rnd(Fraction(allocations[k],total),6) if total else 0.0))
    vals=[allocations[k] for k in sorted({j["tenant_id"] for j in jobs})];squared=sum(v*v for v in vals)
    fairness=dict(jain_index=rnd(Fraction(sum(vals)**2,len(vals)*squared),2) if squared else 0.0,min_max_ratio=rnd(Fraction(min(vals),max(vals)),2) if vals and max(vals) else 0.0)
    return dict(ticks=ledger,jobs=results,tenant_stats=stats,fairness=fairness)
def check_allocation(actual,input_data,workdir=None,args=None):
    with localcontext() as c:
        c.prec=60
        assert_report_projection(actual, reference(input_data))

# Assertions for individual functional requirements.
_full_check_allocation=check_allocation
FR_PROJECTORS={
"FR-01":lambda o:[x["tick"] for x in o["ticks"]],
"FR-02":lambda o:o["ticks"],
"FR-03":lambda o:[j["total_allocated"] for j in o["jobs"]],
"FR-04":lambda o:o["ticks"],
"FR-05":lambda o:o["ticks"],
"FR-06":lambda o:o["ticks"],
"FR-07":lambda o:o["ticks"],
"FR-08":lambda o:[(j["status"],j["completion_tick"],j["reason"]) for j in o["jobs"]],
"FR-09":lambda o:[(j["start_tick"],j["wait_ticks"],j["starvation"]) for j in o["jobs"]],
"FR-10":lambda o:(o["tenant_stats"],o["fairness"])
}
def check_allocation(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_allocation(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))



from functional_tests.P015.oracle_util import projection_equal, assert_report_projection
