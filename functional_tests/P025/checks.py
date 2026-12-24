"""JSON behavior dispatcher oracle; no runtime callable registry."""
import copy
import math
import re
from functional_tests.P016.checks import equal

def reference(inp):
    argv=inp["argv"];commands=inp["commands"];registry=inp.get("handlers",{});hooks=inp.get("hook_defs",[])
    out=dict(command_path=[],parsed_args={},result=None,help=None,hook_log=[],errors=[])
    def error(code,argument=None,position=None,message=None):
        return dict(code=code,argument=argument,position=position,**({"message":message} if message is not None else {}))
    def children(nodes,token): return next((n for n in nodes if token==n["name"] or token in n.get("aliases",[])),None)
    spec=[];node=None;nodes=commands;index=0;help_request=not argv
    if argv and argv[0]=="help": help_request=True;index=1
    while index<len(argv):
        token=argv[index];child=children(nodes,token)
        if child is None:
            if node is None and token not in ("-h","--help"):
                out["errors"]=[error("unknown_command",position=index)];return out
            if help_request:
                out["errors"]=[error("unknown_command",position=index)];return out
            if nodes and not token.startswith("-") and not any(a["kind"]=="positional" for a in spec):
                out["errors"]=[error("unknown_command",position=index)];return out
            break
        node=child;out["command_path"].append(node["name"]);spec+=node.get("args",[]);nodes=node.get("subcommands",[]);index+=1
    names={a["name"]:a for a in spec};flags={a["flag"]:a for a in spec if a["kind"]!="positional"};positionals=[a for a in spec if a["kind"]=="positional"]
    supplied=set();known=[];unknown=[];posindex=0;options=True
    def supply(a,token,position,flag_position):
        name=a["name"]
        if name in supplied:
            known.append(error("duplicate_argument",name,flag_position));return
        supplied.add(name)
        if token is None: known.append(error("invalid_value",name,flag_position));return
        try:
            if a["type"]=="string": value=token
            elif a["type"]=="int":
                if not re.fullmatch(r"[+-]?[0-9]+",token): raise ValueError()
                value=int(token)
            elif a["type"]=="float":
                if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",token): raise ValueError()
                value=float(token)
                if not math.isfinite(value): raise ValueError()
            else:
                if token not in ("true","false"): raise ValueError()
                value=token=="true"
        except ValueError:
            known.append(error("invalid_value",name,position));return
        if "choices" in a and not any(equal(value,x) for x in a["choices"]):
            known.append(error("invalid_choice",name,position));return
        out["parsed_args"][name]=value
    while index<len(argv):
        token=argv[index]
        if options and token=="--": options=False;index+=1;continue
        if options and token in ("-h","--help"): help_request=True;index+=1;continue
        if options and token.startswith("-"):
            flag,sep,value=token.partition("=");a=flags.get(flag)
            if a is None: unknown.append(error("unknown_argument",position=index));index+=1;continue
            if a["kind"]=="boolean":
                supply(a,value if sep else "true",index,index);index+=1;continue
            if sep:
                supply(a,value,index,index);index+=1;continue
            if index+1<len(argv):
                supply(a,argv[index+1],index+1,index);index+=2;continue
            supply(a,None,index,index);index+=1;continue
        if posindex<len(positionals):
            a=positionals[posindex];posindex+=1;supply(a,token,index,index)
        else: unknown.append(error("unknown_argument",position=index))
        index+=1
    if help_request:
        def help_arg(a):
            return dict(name=a["name"],kind=a["kind"],type=a["type"],flag=a.get("flag"),required=a.get("required",a["kind"]=="positional"),default=a.get("default",False if a["kind"]=="boolean" else None),choices=a.get("choices"))
        out.update(parsed_args={},result=None,errors=[],hook_log=[])
        out["help"]=dict(name=" ".join(out["command_path"]),description=node.get("description","") if node else "",aliases=sorted(node.get("aliases",[])) if node else [],args=[help_arg(a) for a in spec],commands=[dict(name=n["name"],aliases=sorted(n.get("aliases",[])),description=n.get("description","")) for n in sorted(nodes,key=lambda n:n["name"])])
        return out
    for a in spec:
        name=a["name"]
        if name not in supplied:
            if a.get("required",a["kind"]=="positional"): known.append(error("missing_argument",name))
            else: out["parsed_args"][name]=a.get("default",False if a["kind"]=="boolean" else None)
    rank={a["name"]:i for i,a in enumerate(spec)}
    known.sort(key=lambda e:(rank[e["argument"]],-1 if e["position"] is None else e["position"]))
    out["errors"]=known+sorted(unknown,key=lambda e:e["position"])
    if out["errors"]: return out
    if node is None or node.get("handler_id") not in registry:
        out["errors"]=[error("missing_handler")];return out
    path=out["command_path"];scopes=[""]+[".".join(path[:i]) for i in range(1,len(path)+1)]
    def invoke(handler):
        behavior=registry[handler];kind=behavior["kind"]
        if kind=="return": return copy.deepcopy(behavior.get("value"))
        if kind=="echo_args": return copy.deepcopy(out["parsed_args"])
        if kind=="echo_context": return {"command_path":list(path)}
        raise RuntimeError(behavior.get("message","handler raised"))
    for phase,scope_order in (("before",scopes),("after",list(reversed(scopes)))):
        if phase=="after":
            try: out["result"]=invoke(node["handler_id"])
            except RuntimeError as exc:
                out["errors"]=[error("handler_error",message=str(exc))];return out
        for scope in scope_order:
            for hook in sorted((h for h in hooks if h["when"]==phase and h["where"]==scope),key=lambda h:h["handler_id"]):
                out["hook_log"].append({"hook":hook["handler_id"],"phase":phase})
                try: invoke(hook["handler_id"])
                except RuntimeError as exc:
                    out["errors"]=[error("hook_error",message=str(exc))];return out
    return out
def check_dispatch(actual,input_data,workdir=None,args=None):
    expected=reference(input_data)
    for key in ("command_path","parsed_args","result"): assert json_equal(actual[key],expected[key]),key
    for key in ("help","hook_log"): assert_report_projection(actual[key],expected[key])
    assert len(actual["errors"])==len(expected["errors"])
    for got,want in zip(actual["errors"],expected["errors"]):
        for key,value in want.items(): assert got[key]==value,(key,got,want)
        assert isinstance(got["message"],str)
        if want["code"] not in ("handler_error", "hook_error"): assert got["message"]

# Assertions for individual functional requirements.
_full_check_dispatch=check_dispatch
FR_PROJECTORS={
"FR-01":lambda o:o["command_path"],
"FR-02":lambda o:(o["parsed_args"],o["help"]),
"FR-03":lambda o:(o["parsed_args"],[(e["code"],e["argument"],e["position"]) for e in o["errors"]]),
"FR-04":lambda o:([(e["code"],e["argument"],e["position"]) for e in o["errors"]],o["hook_log"] if any(e["code"] in ("unknown_command","unknown_argument","missing_argument","duplicate_argument","invalid_value","invalid_choice") for e in o["errors"]) else []),
"FR-05":lambda o:(o["command_path"],o["parsed_args"]),
"FR-06":lambda o:(o["hook_log"],o["result"]),
"FR-07":lambda o:o["help"],
"FR-08":lambda o:(o["result"],[(e["code"],e.get("message") if e["code"] in ("hook_error","handler_error") else None) for e in o["errors"]]),
"FR-09":lambda o:(o["command_path"],[(e["code"],e["position"]) for e in o["errors"] if e["code"]=="unknown_command"])
}
def check_dispatch(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_dispatch(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    if fr in ("FR-02","FR-03","FR-05"):
        assert json_equal(actual["parsed_args"],expected["parsed_args"])
    if fr in ("FR-06","FR-08"):
        assert json_equal(actual["result"],expected["result"])
    if fr=="FR-02": assert_report_projection(actual["help"],expected["help"])
    elif fr=="FR-03": assert projection_equal(FR_PROJECTORS[fr](actual)[1],FR_PROJECTORS[fr](expected)[1])
    elif fr=="FR-05": assert projection_equal(actual["command_path"],expected["command_path"])
    elif fr=="FR-06": assert_report_projection(actual["hook_log"],expected["hook_log"])
    elif fr=="FR-08": assert projection_equal(FR_PROJECTORS[fr](actual)[1],FR_PROJECTORS[fr](expected)[1])
    else: assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))


from functional_tests.P015.oracle_util import projection_equal,assert_report_projection
from functional_tests.shared.jsonutil import json_equal
