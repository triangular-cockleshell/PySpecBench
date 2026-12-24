"""Independent standard-library wire/signature and policy oracle."""
import base64
import hashlib
import hmac
import json
import math
import re
from datetime import datetime,timezone
from decimal import Decimal
from fractions import Fraction

def encoded(data): return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")
def canonical(v): return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
def sign(header,payload,secret):
    prefix=encoded(canonical(header))+"."+encoded(canonical(payload))
    return prefix+"."+encoded(hmac.new(secret.encode("utf-8"),prefix.encode("ascii"),hashlib.sha256).digest())
def timestamp(s):
    assert type(s) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})?",s)
    dt=datetime.fromisoformat(s.replace("Z","+00:00"))
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    dt=dt.astimezone(timezone.utc)
    return Fraction(dt.toordinal()*86400+dt.hour*3600+dt.minute*60+dt.second) + Fraction(dt.microsecond,1000000)
def decode(token):
    if len(token)>2*1024*1024 or not token.isascii(): raise ValueError()
    segments=token.split(".")
    if len(segments)!=3: raise ValueError()
    decoded=[]
    for s in segments:
        if not re.fullmatch(r"[A-Za-z0-9_-]+",s): raise ValueError()
        b=base64.urlsafe_b64decode(s+"="*((-len(s))%4))
        if encoded(b)!=s: raise ValueError()
        decoded.append(b)
    if len(decoded[1])>1024*1024: raise ValueError()
    def pairs(xs):
        d={}
        for k,v in xs:
            if k in d: raise ValueError()
            d[k]=v
        return d
    def bad_constant(s): raise ValueError(s)
    objects=[json.loads(b.decode("utf-8"),object_pairs_hook=pairs,parse_constant=bad_constant) for b in decoded[:2]]
    def scalar(v):
        if isinstance(v,str): v.encode("utf-8")
        elif type(v) is float and not math.isfinite(v): raise ValueError()
        elif isinstance(v,list):
            for x in v: scalar(x)
        elif isinstance(v,dict):
            for k,x in v.items(): k.encode("utf-8");scalar(x)
    for o in objects: scalar(o)
    if not isinstance(objects[0],dict): raise ValueError()
    return objects[0],objects[1],decoded[2],segments[0]+"."+segments[1]
def reference(inp):
    op=inp["operation"];out=dict(token=None,valid=None,claims=None,error=None,unverified=None)
    def fail(code): out.update(valid=False,error={"code":code});return out
    if op=="issue":
        out["token"]=sign({"alg":"HS256","kid":inp["issue_kid"]},{"claims":inp["claims"],"data":inp["payload"]},inp["keys"][inp["issue_kid"]]);out["claims"]=inp["claims"];return out
    try:
        header,payload,signature,prefix=decode(inp["token"])
        if op=="validate" and not all(type(header.get(k)) is str and header[k] for k in ("alg","kid")): return fail("malformed_token")
    except (ValueError,UnicodeError,AssertionError): return fail("malformed_token")
    if op=="parse":
        out["unverified"]={"header":header,"payload":payload};return out
    if header["alg"]!="HS256": return fail("unsupported_alg")
    if header["kid"] not in inp["keys"]: return fail("unknown_kid")
    wanted=hmac.new(inp["keys"][header["kid"]].encode("utf-8"),prefix.encode("ascii"),hashlib.sha256).digest()
    if not hmac.compare_digest(wanted,signature): return fail("bad_signature")
    try:
        assert type(payload) is dict and set(payload)=={"claims","data"} and type(payload["data"]) is dict
        claims=payload["claims"];assert type(claims) is dict
        for k in ("sub","iss","jti"): assert type(claims.get(k)) is str and claims[k]
        dates={k:timestamp(claims[k]) for k in ("issued_at","expires_at","not_before")}
    except (ValueError,AssertionError,KeyError,TypeError): return fail("invalid_payload")
    clock=timestamp(inp["clock"]);skew=Fraction(Decimal(str(inp.get("clock_skew_seconds",0))))
    if clock-dates["expires_at"]>=skew: return fail("expired")
    if dates["not_before"]-clock>skew: return fail("not_yet_valid")
    if claims["jti"] in inp.get("used_jtis",[]): return fail("jti_reused")
    out.update(valid=True,claims=claims);return out

def unverified_equal(actual,expected):
    if expected is None: assert actual is None
    else:
        assert type(actual) is dict
        for key in ("header","payload"): assert json_equal(actual[key],expected[key]),key

def check_token(actual,input_data,workdir=None,args=None):
    expected=reference(input_data)
    for k in ("token","valid","claims"): assert json_equal(actual[k],expected[k]),k
    unverified_equal(actual["unverified"],expected["unverified"])
    if expected["error"] is None: assert actual["error"] is None
    else: assert actual["error"]["code"]==expected["error"]["code"] and actual["error"]["message"]

# Assertions for individual functional requirements.
_full_check_token=check_token
FR_PROJECTORS={
"FR-01":lambda o:o["claims"],
"FR-02":lambda o:o["token"],
"FR-03":lambda o:o["token"],
"FR-04":lambda o:(o["valid"],None if o["error"] is None else o["error"]["code"]),
"FR-06":lambda o:(o["valid"],None if o["error"] is None else o["error"]["code"]),
"FR-07":lambda o:(o["valid"],None if o["error"] is None else o["error"]["code"]),
"FR-08":lambda o:(o["valid"],None if o["error"] is None else o["error"]["code"]),
"FR-09":lambda o:(o["valid"],None if o["error"] is None else o["error"]["code"]),
"FR-10":lambda o:(o["valid"],o["unverified"],None if o["error"] is None else o["error"]["code"])
}
def check_token(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_token(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    if fr=="FR-10":
        unverified_equal(actual["unverified"],expected["unverified"])
        assert projection_equal((actual["valid"],None if actual["error"] is None else actual["error"]["code"]),
                                (expected["valid"],None if expected["error"] is None else expected["error"]["code"]))
    else: assert projection_equal(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected)), fr



from functional_tests.P015.oracle_util import projection_equal
from functional_tests.shared.jsonutil import json_equal
