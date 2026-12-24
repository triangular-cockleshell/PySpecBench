"""UTC ordering, calendar bucket and dependency-safety reference."""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from importlib.resources import files
from functools import lru_cache

@lru_cache(None)
def fixed_zone(name):
    """Read the frozen TZif resource directly, never an OS-preferred database."""
    import tzdata
    from functional_tests.shared.client import HarnessError
    if tzdata.__version__ != "2026.5":
        raise HarnessError("P017 requires frozen tzdata version 2026.5")
    if not isinstance(name, str) or any(p in ("", ".", "..") for p in name.split("/")):
        raise ValueError("invalid bucket_timezone")
    resource = files("tzdata.zoneinfo").joinpath(*name.split("/"))
    try:
        with resource.open("rb") as stream:
            return ZoneInfo.from_file(stream, key=name)
    except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
        raise ValueError("unknown bucket_timezone: " + name) from exc

def instant(s): return datetime.fromisoformat(s.replace("Z","+00:00")).astimezone(timezone.utc)
def reference(inp):
    now=instant(inp["now"]);zone=fixed_zone(inp.get("bucket_timezone","UTC"))
    snaps=inp["snapshots"];times={s["snapshot_id"]:instant(s["timestamp"]) for s in snaps}
    ordered=sorted(sorted(snaps,key=lambda s:s["snapshot_id"]),key=lambda s:times[s["snapshot_id"]],reverse=True)
    reasons={s["snapshot_id"]:[] for s in snaps}
    def bucket(t,kind):
        t=t.astimezone(zone)
        if kind=="day": return t.date().toordinal()
        if kind=="week": return (t.date()-timedelta(days=t.weekday())).toordinal()//7
        return t.year*12+t.month-1
    for policy in inp["policies"]:
        for rule in policy["rules"]:
            typ=rule["type"];selected=[]
            if typ=="keep_last_n": selected=ordered[:rule["n"]]
            elif typ=="keep_younger_than_days": selected=[s for s in snaps if (now-times[s["snapshot_id"]]).days<rule["days"]]
            else:
                kind,count=("day",rule["days"]) if "day_for_days" in typ else ("week",rule["weeks"]) if "week_for_weeks" in typ else ("month",rule["months"])
                current=bucket(now,kind);seen=set()
                for s in ordered:
                    t=times[s["snapshot_id"]];b=bucket(t,kind)
                    if t<=now and current-count+1<=b<=current and b not in seen:
                        seen.add(b);selected.append(s)
            for s in selected: reasons[s["snapshot_id"]].append(rule["rule_id"])
    for s in snaps:
        r=reasons[s["snapshot_id"]];r.sort()
        if s.get("protected",False): r.append("protected")
    children={}
    for s in snaps:
        if s["type"]=="incremental" and reasons[s["snapshot_id"]]: children.setdefault(s["depends_on"],[]).append(s["snapshot_id"])
    violations=[]
    for full in sorted(children):
        if not reasons[full]:
            reasons[full].append("dependency_safety")
            violations.append(dict(snapshot_id=full,reason="kept_incremental_requires_full",dependent_ids=sorted(children[full])))
    decisions=[dict(snapshot_id=s["snapshot_id"],action="keep" if reasons[s["snapshot_id"]] else "delete",reasons=reasons[s["snapshot_id"]] or ["no_keep_rule"]) for s in snaps]
    kept={d["snapshot_id"] for d in decisions if d["action"]=="keep"}
    stats=dict(total=len(snaps),kept=len(kept),deleted=len(snaps)-len(kept),protected_kept=sum(s.get("protected",False) for s in snaps),freed_bytes=sum(s["size_bytes"] for s in snaps if s["snapshot_id"] not in kept),violations=len(violations))
    return dict(decisions=decisions,violations=violations,stats=stats)
def check_retention(actual,input_data,workdir=None,args=None): assert_report_projection(actual, reference(input_data))

# Assertions for individual functional requirements.
_full_check_retention=check_retention
FR_PROJECTORS={
"FR-01":lambda o:[d["snapshot_id"] for d in o["decisions"]],
"FR-02":lambda o:[d["reasons"] for d in o["decisions"]],
"FR-03":lambda o:[d["action"] for d in o["decisions"]],
"FR-04":lambda o:[d["action"] for d in o["decisions"]],
"FR-05":lambda o:[d["action"] for d in o["decisions"]],
"FR-06":lambda o:[d["action"] for d in o["decisions"]],
"FR-07":lambda o:(o["violations"],[d["action"] for d in o["decisions"]]),
"FR-08":lambda o:o["decisions"],
"FR-09":lambda o:o["stats"],
"FR-10":lambda o:[d["action"] for d in o["decisions"]]
}
def check_retention(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_retention(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))


from functional_tests.P015.oracle_util import projection_equal, assert_report_projection
