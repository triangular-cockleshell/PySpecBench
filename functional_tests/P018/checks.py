"""Semantic oracle; undocumented invalid values/hash/sampling are not fixed."""
import itertools
import json
import math
from decimal import Decimal

ABSENT=object()
def finite_number(value): return type(value) is int or (type(value) is float and math.isfinite(value))
def canonical(v): return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
def sample_key(v):
    """Schema sample membership uses numeric value equality; row dedup keeps canonical bytes."""
    if type(v) in (int,float): return ("number",Decimal(str(v)))
    if type(v) is list: return ("array",tuple(sample_key(x) for x in v))
    if type(v) is dict: return ("object",tuple((k,sample_key(x)) for k,x in sorted(v.items())))
    return (type(v).__name__,v)
def valid_value(f,v):
    if v is None: return f.get("nullable",False)
    kind=f["type"]
    if kind=="int": ok=type(v) is int
    elif kind=="number": ok=type(v) is int or (type(v) is float and math.isfinite(v))
    elif kind in ("string","enum"): ok=type(v) is str
    else: ok=type(v) is bool
    if not ok: return False
    if kind in ("int","number"): return ("min" not in f or v>=f["min"]) and ("max" not in f or v<=f["max"])
    if kind=="string": return f.get("min_length",0)<=len(v) and ("max_length" not in f or len(v)<=f["max_length"])
    if kind=="enum": return v in f["enum"]
    return True
def valid_row(fields,row):
    names={f["name"] for f in fields}
    return set(row)<=names and all((f["name"] in row and valid_value(f,row[f["name"]])) or (f["name"] not in row and not f.get("required",True)) for f in fields)
def boundary(f,v):
    if v is None: return f.get("nullable",False)
    k=f["type"]
    if k in ("boolean","enum"): return True
    if k in ("int","number"): return any(b in f and v==f[b] for b in ("min","max"))
    return len(v)==f.get("min_length",0) or ("max_length" in f and len(v)==f["max_length"])
def samples(f):
    k=f["type"]
    if k in ("int","number"):
        default=0
        if "min" in f: default=max(default,f["min"])
        if "max" in f: default=min(default,f["max"])
        step=1 if k=="int" else .5
        values=[default]
        for b,offset in (("min",0),("max",0),("min",step),("max",-step)):
            if b in f and valid_value(f,f[b]+offset): values.append(f[b]+offset)
    elif k=="string": values=["x"*f.get("min_length",0)]+(["x"*f["max_length"]] if "max_length" in f else [])
    elif k=="enum": values=list(f["enum"])
    else: values=[False,True]
    if f.get("nullable",False): values.append(None)
    unique={sample_key(v):v for v in values}
    result=list(unique.values())
    if not f.get("required",True): result.append(ABSENT)
    return result

def applicable_invalid_kinds(field):
    kinds={"wrong_type"}
    if field.get("required",True): kinds.add("required_absence")
    if not field.get("nullable",False): kinds.add("forbidden_null")
    if field["type"] in ("int","number"):
        if "min" in field: kinds.add("below_min")
        if "max" in field: kinds.add("above_max")
    elif field["type"]=="string":
        if field.get("min_length",0)>0: kinds.add("below_min_length")
        if "max_length" in field: kinds.add("above_max_length")
    elif field["type"]=="enum": kinds.add("enum_nonmember")
    return kinds

def observed_invalid_kinds(field, value):
    if value is ABSENT: return {"required_absence"} if field.get("required",True) else set()
    if value is None: return {"forbidden_null"} if not field.get("nullable",False) else set()
    kind=field["type"]
    typed=(type(value) is int if kind=="int" else
           type(value) in (int,float) if kind=="number" else
           type(value) is str if kind in ("string","enum") else type(value) is bool)
    if not typed: return {"wrong_type"}
    result=set()
    if kind in ("int","number"):
        if "min" in field and value<field["min"]: result.add("below_min")
        if "max" in field and value>field["max"]: result.add("above_max")
    elif kind=="string":
        if len(value)<field.get("min_length",0): result.add("below_min_length")
        if "max_length" in field and len(value)>field["max_length"]: result.add("above_max_length")
    elif kind=="enum" and value not in field["enum"]: result.add("enum_nonmember")
    return result

def assert_invalid_candidates(rows, input_data):
    """Require semantic violation coverage when the complete minimum set fits.

    The invalid values and deterministic hash are still implementation-defined.
    A candidate varies one field from the declared valid baseline.
    """
    fields=input_data["fields"]
    if not fields: return
    baseline={f["name"]:samples(f)[0] for f in fields}
    wanted={(f["name"],kind) for f in fields for kind in applicable_invalid_kinds(f)}
    observed=set()
    for row in rows:
        if row["category"]!="invalid": continue
        values=row["values"]
        changed=[f for f in fields if f["name"] not in values or sample_key(values[f["name"]])!=sample_key(baseline[f["name"]])]
        assert len(changed)==1, "invalid candidates vary exactly one baseline field"
        field=changed[0]
        kinds=observed_invalid_kinds(field,values.get(field["name"],ABSENT))
        assert kinds, "an invalid candidate must exercise a declared violation"
        observed.update((field["name"],kind) for kind in kinds)
    sets=[samples(f) for f in fields]
    valid_bound=(math.prod(map(len,sets)) if input_data.get("options",{}).get("combination_mode",False)
                 else 1+sum(len(s)-1 for s in sets))
    cap=input_data.get("options",{}).get("max_rows",10000)
    if cap>=valid_bound+len(wanted):
        assert wanted<=observed, "missing applicable invalid candidates: "+repr(sorted(wanted-observed))
def check_generation(actual,input_data,workdir=None,args=None):
    fields=input_data["fields"];rows=actual["rows"];cap=input_data.get("options",{}).get("max_rows",10000)
    assert_invalid_candidates(rows,input_data)
    serialized=[canonical(r["values"]) for r in rows]
    assert len(serialized)==len(set(serialized)) and len(rows)<=cap
    categories=[]
    for r in rows:
        values=r["values"]
        c="invalid" if not valid_row(fields,values) else "boundary" if any(f["name"] in values and boundary(f,values[f["name"]]) for f in fields) else "valid"
        assert r["category"]==c
        categories.append(c)
    assert categories==sorted(categories,key=("valid","boundary","invalid").index)
    coverage=[]
    for f in fields:
        name=f["name"];kind=f["type"]
        rules=["type"]
        if kind in ("int","number") and ("min" in f or "max" in f): rules.append("range")
        if kind=="enum": rules.append("enum")
        if kind=="string": rules.append("length")
        rules+=["nullability","optionality"]
        for rule in rules:
            count=0
            for r in rows:
                v=r["values"].get(name,ABSENT)
                if rule=="optionality": hit=v is ABSENT
                elif rule=="nullability": hit=v is None
                elif rule=="type": hit=v is not ABSENT and v is not None
                elif rule=="range": hit=finite_number(v) and any(b in f and ((v<=f[b]) if b=="min" else (v>=f[b])) for b in ("min","max"))
                elif rule=="enum": hit=type(v) is str
                else: hit=type(v) is str and (len(v)<=f.get("min_length",0) or ("max_length" in f and len(v)>=f["max_length"]))
                count+=bool(hit)
            coverage.append(dict(rule=name+"."+rule,exercised=count,covered=count>0))
    assert_report_projection(actual["coverage"],coverage)
    summary=dict(total_rows=len(rows),unique_rows=len(rows),rules_total=len(coverage),rules_covered=sum(x["covered"] for x in coverage))
    summary.update({c:categories.count(c) for c in ("valid","boundary","invalid")})
    assert_report_projection(actual["summary"],summary)
    if not fields:
        assert len(rows)==1 and rows[0]["category"]=="valid" and json_equal(rows[0]["values"],{})
        return
    sets=[samples(f) for f in fields]
    product_size=math.prod(len(x) for x in sets)
    good=[r["values"] for r in rows if r["category"]!="invalid"]
    good_keys={sample_key(r) for r in good}
    if input_data.get("options",{}).get("combination_mode",False) and product_size<=cap:
        expected={sample_key({f["name"]:v for f,v in zip(fields,combo) if v is not ABSENT}) for combo in itertools.product(*sets)}
        assert expected<=good_keys
    # A covering valid subset needs exactly max(sample counts) rows; no Cartesian construction.
    combination=input_data.get("options",{}).get("combination_mode",False)
    if combination and cap>=max(map(len,sets)):
        for f,values in zip(fields,sets):
            for v in values:
                assert any((f["name"] not in r) if v is ABSENT else (f["name"] in r and sample_key(r[f["name"]])==sample_key(v)) for r in good)

_full_generation=check_generation
def derived_category(fields,values):
    if not valid_row(fields,values): return "invalid"
    return "boundary" if any(f["name"] in values and boundary(f,values[f["name"]]) for f in fields) else "valid"
def coverage_model(fields,rows):
    result=[]
    for f in fields:
        name=f["name"];kind=f["type"];rules=["type"]
        if kind in ("int","number") and ("min" in f or "max" in f): rules.append("range")
        if kind=="enum": rules.append("enum")
        if kind=="string": rules.append("length")
        for rule in rules+["nullability","optionality"]:
            count=0
            for row in rows:
                v=row["values"].get(name,ABSENT)
                if rule=="optionality": hit=v is ABSENT
                elif rule=="nullability": hit=v is None
                elif rule=="type": hit=v is not ABSENT and v is not None
                elif rule=="range": hit=type(v) in (int,float) and any(k in f and (v<=f[k] if k=="min" else v>=f[k]) for k in ("min","max"))
                elif rule=="enum": hit=type(v) is str
                else: hit=type(v) is str and (len(v)<=f.get("min_length",0) or ("max_length" in f and len(v)>=f["max_length"]))
                count+=bool(hit)
            result.append(dict(rule=name+"."+rule,exercised=count,covered=count>0))
    return result
def check_generation(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_generation(actual,input_data,workdir,args)
    fields=input_data["fields"];rows=actual["rows"];cap=input_data.get("options",{}).get("max_rows",10000)
    keys=[canonical(r["values"]) for r in rows];good=[r["values"] for r in rows if r["category"]!="invalid"];sets=[samples(f) for f in fields]
    if fr=="FR-01": assert all(set(r["values"])<={f["name"] for f in fields} for r in rows)
    elif fr=="FR-02":
        if not fields: assert len(rows)==1 and rows[0]["category"]=="valid" and json_equal(rows[0]["values"],{})
        elif cap>=1+sum(len(s)-1 for s in sets)+sum(len(applicable_invalid_kinds(f)) for f in fields):
            baseline={f["name"]:samples(f)[0] for f in fields}
            wanted={sample_key(baseline)}
            for f,values in zip(fields,sets):
                for v in values:
                    row=dict(baseline)
                    if v is ABSENT: row.pop(f["name"])
                    else: row[f["name"]]=v
                    wanted.add(sample_key(row))
            if not input_data.get("options",{}).get("combination_mode",False):
                assert wanted<={sample_key(r) for r in good}
    elif fr=="FR-03":
        assert_invalid_candidates(rows,input_data)
    elif fr=="FR-04":
        assert len(rows)<=cap
        if input_data.get("options",{}).get("combination_mode",False):
            size=math.prod(map(len,sets))
            if size<=cap:
                wanted={sample_key({f["name"]:v for f,v in zip(fields,combo) if v is not ABSENT}) for combo in itertools.product(*sets)}
                assert wanted<={sample_key(r) for r in good}
            if sets and cap>=max(map(len,sets)):
                for f,values in zip(fields,sets):
                    for v in values:
                        assert any((f["name"] not in r) if v is ABSENT else (f["name"] in r and sample_key(r[f["name"]])==sample_key(v)) for r in good)
    elif fr=="FR-05": assert len(keys)==len(set(keys)) and actual["summary"]["unique_rows"]==len(rows)
    elif fr=="FR-06": assert [r["category"] for r in rows]==sorted([r["category"] for r in rows],key=("valid","boundary","invalid").index)
    elif fr=="FR-07":
        cov=coverage_model(fields,rows);assert_report_projection(actual["coverage"],cov)
        assert json_equal(actual["summary"]["rules_total"],len(cov)) and json_equal(actual["summary"]["rules_covered"],sum(x["covered"] for x in cov))
    elif fr=="FR-08":
        assert all(r["category"]==derived_category(fields,r["values"]) for r in rows)
        assert actual["summary"]["total_rows"]==len(rows)
        for c in ("valid","boundary","invalid"): assert actual["summary"][c]==sum(r["category"]==c for r in rows)
    elif fr=="FR-09": assert len(rows)<=cap  # repeatability is tested by a two-call property.
    elif fr=="FR-10": assert len(rows)<=cap
    else: raise AssertionError(fr)

from functional_tests.P015.oracle_util import assert_report_projection
from functional_tests.shared.jsonutil import json_equal

