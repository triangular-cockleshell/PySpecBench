"""Small-workload canonical LCS oracle, independent of difflib."""
from decimal import Decimal,localcontext
from functools import lru_cache
import re

def rounded(n,d):
    if not d: return 1.0
    with localcontext() as c:
        c.prec=60
        return float((Decimal(n)/Decimal(d)).quantize(Decimal("0.000001")))
def lines(s):
    if s=="": return []
    result=s.replace("\r\n","\n").replace("\r","\n").split("\n")
    if result[-1]=="": result.pop()
    return result
def alignment(a,b,case_sensitive):
    @lru_cache(None)
    def pick(i,j):
        if i==len(a) or j==len(b): return ()
        candidates=[pick(i+1,j),pick(i,j+1)]
        if (a[i] if case_sensitive else a[i].casefold())==(b[j] if case_sensitive else b[j].casefold()):
            candidates.append(((i,j),)+pick(i+1,j+1))
        return min(candidates,key=lambda p:(-len(p),p))
    return pick(0,0)
def spans(a,b,case_sensitive):
    pairs=alignment(a,b,case_sensitive);result=[];i=j=0
    for x,y in pairs+((len(a),len(b)),):
        if x>i or y>j:
            kind="replace" if x>i and y>j else "delete" if x>i else "insert"
            result.append((kind,i,x,j,y))
        if x<len(a):
            if result and result[-1][0]=="equal" and result[-1][2]==x and result[-1][4]==y:
                t,p,_,q,_=result.pop();result.append((t,p,x+1,q,y+1))
            else: result.append(("equal",x,x+1,y,y+1))
        i,j=x+1,y+1
    return result,pairs
def reference(inp):
    a,b=lines(inp["old_text"]),lines(inp["new_text"]);opt=inp.get("options",{})
    cs=opt.get("case_sensitive",True);context=opt.get("context_lines",3)
    records,pairs=spans(a,b,cs)
    added=removed=changed=0;denom=len(pairs)
    for t,i,x,j,y in records:
        if t=="equal": continue
        n,m=x-i,y-j;denom+=max(n,m)
        changed+=min(n,m);added+=max(0,m-n);removed+=max(0,n-m)
    # Clip equal context in line coordinates before merging touching windows.
    windows=[]
    for idx,(t,i,x,j,y) in enumerate(records):
        if t=="equal": continue
        lo,hi=idx,idx+1;left=right=0
        if idx and records[idx-1][0]=="equal": lo-=1;left=min(context,records[lo][2]-records[lo][1])
        if idx+1<len(records) and records[idx+1][0]=="equal": hi+=1;right=min(context,records[hi-1][2]-records[hi-1][1])
        start_old=i-left;end_old=x+right;start_new=j-left;end_new=y+right
        if windows and start_old<=windows[-1][1] and start_new<=windows[-1][3]:
            windows[-1]=(windows[-1][0],end_old,windows[-1][2],end_new)
        else: windows.append((start_old,end_old,start_new,end_new))
    blocks=[]
    for si,ei,sj,ej in windows:
        changes=[]
        for t,i,x,j,y in records:
            if t=="equal":
                n=max(i,si);m=min(x,ei)
                if n>=m: continue
                jj=j+(n-i);yy=jj+(m-n);i,x,j,y=n,m,jj,yy
            elif not (si<=i and x<=ei and sj<=j and y<=ej): continue
            char=[]
            if t=="replace" and opt.get("diff_mode","line")=="line_plus_char":
                for oi,nj in zip(range(i,x),range(j,y)):
                    old,new=a[oi],b[nj];small,matched=spans(old,new,cs)
                    similarity=1 if not old and not new else 2*len(matched)/(len(old)+len(new))
                    if similarity>=opt.get("similarity_threshold",.6):
                        char.append(dict(old_line=oi,new_line=nj,changes=[dict(type=k,old_start=p,old_end=q,new_start=r,new_end=s,old_text=old[p:q],new_text=new[r:s]) for k,p,q,r,s in small]))
            changes.append(dict(type=t,old_lines=a[i:x],new_lines=b[j:y],char_diffs=char))
        blocks.append(dict(old_start=si,old_end=ei,new_start=sj,new_end=ej,changes=changes))
    def words(s):
        return {m.group() if cs else m.group().casefold() for m in re.finditer(r"\w+",s,re.UNICODE)}
    old_words,new_words=words(inp["old_text"]),words(inp["new_text"]);union=old_words|new_words
    token_score=0.0 if bool(a)!=bool(b) else rounded(len(old_words&new_words),len(union))
    return dict(diff_blocks=blocks,similarity=dict(overall=rounded(2*len(pairs),len(a)+len(b)),exact_line_match=rounded(len(pairs),denom),token_overlap=token_score),stats=dict(added=added,removed=removed,changed=changed,unchanged=len(pairs),blocks=len(blocks)))
def check_diff(actual,input_data,workdir=None,args=None): assert_report_projection(actual,reference(input_data))

# Assertions for individual functional requirements.
_full_check_diff=check_diff
FR_PROJECTORS={
"FR-01":lambda o:[(b["old_start"],b["old_end"],b["new_start"],b["new_end"],[(c["type"],c["old_lines"],c["new_lines"]) for c in b["changes"]]) for b in o["diff_blocks"]],
"FR-02":lambda o:[[(c["type"],c["old_lines"],c["new_lines"]) for c in b["changes"]] for b in o["diff_blocks"]],
"FR-03":lambda o:[(b["old_start"],b["old_end"],b["new_start"],b["new_end"]) for b in o["diff_blocks"]],
"FR-04":lambda o:(o["similarity"]["overall"],o["similarity"]["exact_line_match"]),
"FR-05":lambda o:o["similarity"]["token_overlap"],
"FR-06":lambda o:[[c["char_diffs"] for c in b["changes"]] for b in o["diff_blocks"]],
"FR-07":lambda o:o["stats"],
"FR-08":lambda o:[[(c["old_lines"],c["new_lines"]) for c in b["changes"]] for b in o["diff_blocks"]],
"FR-09":lambda o:o["stats"]
}
def check_diff(actual,input_data,workdir=None,args=None):
    fr=(args or {}).get("fr")
    if fr is None: return _full_check_diff(actual,input_data,workdir,args)
    assert fr in FR_PROJECTORS, fr
    expected=reference(input_data)
    assert_report_projection(FR_PROJECTORS[fr](actual),FR_PROJECTORS[fr](expected))



from functional_tests.P015.oracle_util import projection_equal,assert_report_projection
