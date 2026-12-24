"""Independent role graph and typed condition oracle."""
import yaml

def equal(a,b):
    if type(a) is bool or type(b) is bool: return type(a) is type(b) and a == b
    if isinstance(a,(int,float)) and isinstance(b,(int,float)): return a == b
    if type(a) is not type(b): return False
    if isinstance(a,list): return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    if isinstance(a,dict): return set(a)==set(b) and all(equal(a[k],b[k]) for k in a)
    return a == b

def condition(c,attrs):
    missing=False
    def value(x):
        nonlocal missing
        if isinstance(x,dict) and set(x)=={"attr"}:
            if x["attr"] not in attrs: missing=True
            return attrs.get(x["attr"])
        if isinstance(x,dict) and set(x)=={"literal"}: return x["literal"]
        return x
    def evaluate(x):
        op=x["op"]
        if op in ("and","or","not"):
            children=[evaluate(y) for y in x["operands"]]
            return all(children) if op=="and" else any(children) if op=="or" else not children[0]
        a,b=value(x["left"]),value(x["right"])
        if op=="eq": return equal(a,b)
        if op=="neq": return not equal(a,b)
        if op in ("gt","gte","lt","lte"):
            compatible=(type(a) in (int,float) and type(b) in (int,float)) or (type(a) is str and type(b) is str)
            return compatible and {"gt":lambda:a>b,"gte":lambda:a>=b,"lt":lambda:a<b,"lte":lambda:a<=b}[op]()
        if op=="in": a,b=b,a
        if isinstance(a,str) and isinstance(b,str): return b in a
        if isinstance(a,list): return any(equal(y,b) for y in a)
        if isinstance(a,dict) and isinstance(b,str): return b in a
        return False
    result=evaluate(c)
    return bool(result) and not missing

def reference(inp):
    policy=inp.get("policy")
    if policy is None: policy=yaml.safe_load(inp["policy_yaml"])
    roles={x["name"]:x for x in policy["roles"]};users={x["name"]:x for x in policy["users"]}
    decisions=[]
    for req in inp["requests"]:
        matches=[]; effective=set()
        def visit(name):
            if name in effective: return
            effective.add(name)
            for parent in roles[name].get("parents",[]): visit(parent)
        if req["user"] in users:
            for name in users[req["user"]].get("roles",[]): visit(name)
            for name in sorted(effective):
                for index,p in enumerate(roles[name].get("permissions",[])):
                    if req["action"]!=p["action"]: continue
                    result=True if p.get("conditions") is None else condition(p["conditions"],req.get("attributes",{}))
                    for pattern in sorted(set(p["resources"])):
                        a,b=pattern.split(":"),req["resource"].split(":")
                        if len(a)==len(b) and all(x=="*" or x==y for x,y in zip(a,b)):
                            matches.append(dict(role=name,permission_index=index,action=p["action"],resource=pattern,effect=p["effect"],condition_result=result))
        effects={p["effect"] for p in matches if p["condition_result"]}
        reason="unknown_user" if req["user"] not in users else "explicit_deny" if "deny" in effects else "explicit_allow" if "allow" in effects else "no_matching_rule"
        decisions.append(dict(user=req["user"],action=req["action"],resource=req["resource"],decision="allow" if reason=="explicit_allow" else "deny",reason=reason,matched_rules=matches))
    return dict(validation=dict(errors=[],warnings=[]),decisions=decisions)

def check_policy(actual,input_data,workdir=None,args=None):
    assert_report_projection(actual, reference(input_data))

# Assertions for individual functional requirements.
_full_check_policy=check_policy
FR_PROJECTORS={
"FR-01":lambda o:(o["validation"],[(d["user"],d["action"],d["resource"],d["reason"]) for d in o["decisions"]]),
"FR-02":lambda o:[[r["effect"] for r in d["matched_rules"]] for d in o["decisions"]],
"FR-03":lambda o:o["validation"],
"FR-04":lambda o:[[(r["role"],r["permission_index"]) for r in d["matched_rules"]] for d in o["decisions"]],
"FR-05":lambda o:[[(r["role"],r["permission_index"],r["resource"]) for r in d["matched_rules"]] for d in o["decisions"]],
"FR-06":lambda o:[[r["condition_result"] for r in d["matched_rules"]] for d in o["decisions"]],
"FR-07":lambda o:[(d["decision"],d["reason"]) for d in o["decisions"]],
"FR-08":lambda o:[(d["decision"],d["reason"]) for d in o["decisions"]],
"FR-09":lambda o:[d["matched_rules"] for d in o["decisions"]],
"FR-10":lambda o:([(d["user"],d["action"],d["resource"],d["reason"]) for d in o["decisions"]],o["validation"])
}
def check_policy(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_policy(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))


from functional_tests.P015.oracle_util import projection_equal, assert_report_projection
