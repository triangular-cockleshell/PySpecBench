"""Field-position, document-frequency and fixed score oracle."""
import math
import re
from decimal import Decimal
from fractions import Fraction
from functional_tests.P015.oracle_util import assert_report_projection
from functional_tests.shared.jsonutil import json_equal

def statistics_equal(actual,expected):
    for key in ("document_count","unique_terms","total_postings","document_frequency"):
        assert json_equal(actual[key],expected[key]), key
    assert list(actual["document_frequency"])==sorted(actual["document_frequency"]), "document_frequency key order"

def matches_equal(actual,expected):
    assert_report_projection(actual,[{"id":m["id"],"score":m["score"]} for m in expected])

def public_result_equal(actual,expected):
    """Compare known search fields; semantic df maps stay complete and exact."""
    matches_equal(actual["matches"],expected["matches"])
    statistics_equal(actual["statistics"],expected["statistics"])
    assert json_equal(actual["total"],expected["total"])

def decimal_score(fields,pairs,weights,documents,df):
    """Exact decimal tf; frozen binary64 ln is converted once through str."""
    score=Fraction(0)
    for term,restriction in sorted(pairs,key=lambda p:(p[0],p[1] or "")):
        tf=sum((weights[field]*sum(group.count(term) for group in fields[field])
                for field in ([restriction] if restriction else ["title","body","tags"])),Fraction(0))
        idf=Fraction(Decimal(str(1.0+math.log((documents+1)/(df[term]+1)))))
        score+=tf*idf
    try:
        returned=float(round(score,6))
    except OverflowError as exc:
        raise ValueError("search score exceeds finite binary64 range") from exc
    if not math.isfinite(returned):
        raise ValueError("search score exceeds finite binary64 range")
    return returned

def tokens(text,config):
    # Unicode letters/digits only, underscore and combining marks are delimiters.
    chunks=[];current=[]
    for c in text.casefold():
        if c.isalpha() or c.isdigit(): current.append(c)
        elif current: chunks.append("".join(current));current=[]
    if current: chunks.append("".join(current))
    stop={s.casefold() for s in config.get("stopwords",[])};minimum=config.get("min_token_length",1)
    return [x for x in chunks if len(x)>=minimum and x not in stop]
def reference(inp,documents=None):
    docs=inp.get("documents",[]) if documents is None else documents
    config=inp.get("config",{});weights=dict(title=3.,body=1.,tags=2.);weights.update(config.get("weights",{}))
    weights={key:Fraction(Decimal(str(value))) for key,value in weights.items()}
    indexed={d["id"]:dict(title=[tokens(d["title"],config)],body=[tokens(d["body"],config)],tags=[tokens(t,config) for t in d.get("tags",[])]) for d in docs}
    df={};posting=0
    for fields in indexed.values():
        seen=set()
        for groups in fields.values():
            ts={t for group in groups for t in group};posting+=len(ts);seen|=ts
        for t in seen: df[t]=df.get(t,0)+1
    stats=dict(document_count=len(docs),unique_terms=len(df),total_postings=posting,document_frequency={t:df[t] for t in sorted(df)})
    result=dict(matches=[],total=0,statistics=stats,message="")
    if inp["operation"]!="search": return result
    text=inp["query"]["text"];clauses=[]
    for m in re.finditer(r'(-)?(?:"([^"]*)"|([^\s":]+))(?::(title|body|tags))?',text):
        negative,phrase,atom,field=m.groups();words=tokens(phrase if phrase is not None else atom,config)
        if words: clauses.append((bool(negative),field,words))
    def matched(fields,field,words):
        fs=[field] if field else ["title","body","tags"]
        return any(any(group[i:i+len(words)]==words for i in range(len(group)-len(words)+1)) for f in fs for group in fields[f])
    matches=[]
    if clauses:
        for doc_id,fields in indexed.items():
            if not all(not matched(fields,f,w) if neg else matched(fields,f,w) for neg,f,w in clauses): continue
            pairs={(word,f) for neg,f,w in clauses if not neg for word in w}
            matches.append(dict(id=doc_id,score=decimal_score(fields,pairs,weights,len(docs),df)))
    matches.sort(key=lambda m:(-m["score"],m["id"]));result["total"]=len(matches)
    q=inp["query"];start=q.get("offset",0);result["matches"]=matches[start:start+q.get("limit",10)]
    return result
def check_index(actual,input_data,workdir=None,args=None):
    args=args or {}
    if input_data["operation"] in ("add_document","delete_document","load_snapshot","save_snapshot") and "documents" not in args:
        # Caller must supply the known corpus when the snapshot representation is opaque.
        assert "starting_documents" in args, "snapshot update requires an explicit known-corpus oracle"
    docs=args.get("documents",args.get("starting_documents"))
    if docs is not None: docs=list(docs)
    else: docs=input_data.get("documents",[])
    if input_data["operation"]=="add_document": docs=docs+[input_data["document"]]
    if input_data["operation"]=="delete_document": docs=[d for d in docs if d["id"]!=input_data["document_id"]]
    expected=reference(input_data,docs)
    public_result_equal(actual,expected)
    assert actual["message"]==expected["message"]
    if input_data["operation"] not in ("search","stats"): assert actual["snapshot"] is not None

_full_index=check_index
def check_index(actual,input_data,workdir=None,args=None):
    args=args or {};fr=args.get("fr")
    if fr is None: return _full_index(actual,input_data,workdir,args)
    docs=list(args.get("documents",input_data.get("documents",[])))
    if input_data["operation"]=="add_document": docs.append(input_data["document"])
    if input_data["operation"]=="delete_document": docs=[d for d in docs if d["id"]!=input_data["document_id"]]
    e=reference(input_data,docs)
    if fr in ("FR-01","FR-02","FR-09"): statistics_equal(actual["statistics"],e["statistics"])
    elif fr in ("FR-03","FR-05"): matches_equal(actual["matches"],e["matches"])
    elif fr in ("FR-04","FR-07"): assert [m["id"] for m in actual["matches"]]==[m["id"] for m in e["matches"]] and actual["total"]==e["total"]
    elif fr in ("FR-06","FR-08"):
        statistics_equal(actual["statistics"],e["statistics"])
        assert (actual["snapshot"] is None) is (input_data["operation"] in ("search","stats"))
    else: raise AssertionError(fr)


