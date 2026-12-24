"""Independent small-instance validator and canonical diagnostic oracle."""
from decimal import Decimal
from fractions import Fraction
import re
from functional_tests.P016.checks import equal

ORDER=["falseSchema","type","enum","const","required","additionalProperties","minProperties","maxProperties","minItems","maxItems","uniqueItems","minLength","maxLength","pattern","minimum","maximum","exclusiveMinimum","exclusiveMaximum","multipleOf","anyOf","oneOf"]
def pointer(parts): return "".join("/"+str(p).replace("~","~0").replace("/","~1") for p in parts)
def matches_type(v,t):
    return {"null":v is None,"boolean":type(v) is bool,"integer":type(v) is int,"number":type(v) in (int,float),"string":type(v) is str,"array":type(v) is list,"object":type(v) is dict}[t]
def errors(schema,v,parts=()):
    if schema is True: return []
    if schema is False: return [(parts,"falseSchema")]
    result=[]
    def add(k): result.append((parts,k))
    types=schema.get("type")
    if types is not None and not any(matches_type(v,t) for t in ([types] if isinstance(types,str) else types)): add("type")
    if "enum" in schema and not any(equal(v,x) for x in schema["enum"]): add("enum")
    if "const" in schema and not equal(v,schema["const"]): add("const")
    if type(v) in (int,float):
        for k,func in (("minimum",lambda b:v<b),("maximum",lambda b:v>b),("exclusiveMinimum",lambda b:v<=b),("exclusiveMaximum",lambda b:v>=b)):
            if k in schema and func(schema[k]): add(k)
        if "multipleOf" in schema and (Fraction(Decimal(str(v))) / Fraction(Decimal(str(schema["multipleOf"])))).denominator != 1: add("multipleOf")
    if type(v) is str:
        if "minLength" in schema and len(v)<schema["minLength"]: add("minLength")
        if "maxLength" in schema and len(v)>schema["maxLength"]: add("maxLength")
        if "pattern" in schema and re.search(schema["pattern"],v) is None: add("pattern")
    if type(v) is list:
        if "minItems" in schema and len(v)<schema["minItems"]: add("minItems")
        if "maxItems" in schema and len(v)>schema["maxItems"]: add("maxItems")
        if schema.get("uniqueItems") and any(equal(x,y) for i,x in enumerate(v) for y in v[:i]): add("uniqueItems")
        if "items" in schema:
            for i,x in enumerate(v): result+=errors(schema["items"],x,parts+(i,))
    if type(v) is dict:
        if "minProperties" in schema and len(v)<schema["minProperties"]: add("minProperties")
        if "maxProperties" in schema and len(v)>schema["maxProperties"]: add("maxProperties")
        for k in sorted(set(schema.get("required",[]))-set(v)): result.append((parts+(k,),"required"))
        props=schema.get("properties",{})
        for k in sorted(v):
            if k in props: result+=errors(props[k],v[k],parts+(k,))
            elif schema.get("additionalProperties") is False: result.append((parts+(k,),"additionalProperties"))
            elif isinstance(schema.get("additionalProperties"),dict): result+=errors(schema["additionalProperties"],v[k],parts+(k,))
    for k in ("anyOf","oneOf"):
        if k in schema:
            good=sum(not errors(child,v,parts) for child in schema[k])
            if not (good>0 if k=="anyOf" else good==1): add(k)
    def key(pair):
        p,k=pair
        # Structural components, not escaped pointer lexicography; a prefix sorts before children.
        return tuple((0,x) if isinstance(x,str) else (1,x) for x in p),ORDER.index(k)
    return sorted(result,key=key)
def check_validation(actual,input_data,workdir=None,args=None):
    all_errors=input_data.get("mode","all_errors")=="all_errors"
    for result,v in zip(actual["results"],input_data["instances"]):
        wanted=errors(input_data["schema"],v)
        if not all_errors: wanted=wanted[:1]
        assert [(e["path"],e["keyword"]) for e in result["errors"]]==[(pointer(p),k) for p,k in wanted]
        assert result["valid"] is (not wanted)

_full_validation=check_validation
def check_validation(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_validation(actual,input_data,workdir,args)
    keywords={"FR-02":{"type"},"FR-03":{"required","additionalProperties","minProperties","maxProperties"},"FR-04":{"minItems","maxItems","uniqueItems"},"FR-05":{"minLength","maxLength","pattern"},"FR-06":{"minimum","maximum","exclusiveMinimum","exclusiveMaximum","multipleOf"},"FR-07":{"enum","const"},"FR-08":{"anyOf","oneOf"}}
    for r,v in zip(actual["results"],input_data["instances"]):
        want=errors(input_data["schema"],v)
        if input_data.get("mode","all_errors")=="first_error": want=want[:1]
        pairs=[(pointer(p),k) for p,k in want];got=[(x["path"],x["keyword"]) for x in r["errors"]]
        if fr in keywords: assert [x for x in got if x[1] in keywords[fr]]==[x for x in pairs if x[1] in keywords[fr]]
        elif fr in ("FR-01","FR-09"): assert got==pairs
        elif fr=="FR-10": assert got==pairs and r["valid"] is (not pairs)
        else: raise AssertionError(fr)


