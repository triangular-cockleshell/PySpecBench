"""Independent semantic checks for version 2.0; no generated code is imported."""
import math
from fractions import Fraction

def equivalent(actual, expected, tolerance=1e-9):
    if isinstance(expected,dict):
        assert isinstance(actual,dict) and set(expected)<=set(actual)
        for k,v in expected.items(): equivalent(actual[k],v,tolerance)
    elif isinstance(expected,list):
        assert isinstance(actual,list) and len(actual)==len(expected)
        for a,b in zip(actual,expected): equivalent(a,b,tolerance)
    elif type(expected) in (int,float):
        assert type(actual) in (int,float) and (type(actual) is int or math.isfinite(actual))
        assert type(expected) is int or math.isfinite(expected)
        assert abs(Fraction(actual)-Fraction(expected))<=Fraction(tolerance), (actual,expected)
    else: assert type(actual) is type(expected) and actual==expected, (actual,expected)


def limiter_reference(inp):
    mode=inp['mode']; states={}; out=[]; default=object()
    frac=lambda x:Fraction(x)
    for _,e in sorted(enumerate(inp['events']),key=lambda x:(x[1]['timestamp_ms'],x[0])):
        key=e.get('key',default); t=frac(e['timestamp_ms'])/1000
        if mode=='token_bucket':
            cap=frac(inp['capacity']) if inp.get('burst',True) else Fraction(1)
            rate=frac(inp['refill_per_second'])
            old,tokens=states.get(key,(t,cap)); tokens=min(cap,tokens+(t-old)*rate)
            allowed=tokens>=1
            if allowed: tokens-=1
            remaining=tokens; retry=Fraction(0) if allowed else (1-tokens)/rate
            states[key]=(t,tokens)
        else:
            window=frac(inp['window_seconds']); limit=inp['max_requests']
            history=[old for old in states.get(key,[]) if old>t-window]
            allowed=len(history)<limit
            if allowed: history.append(t)
            remaining=limit-len(history); retry=Fraction(0) if allowed else history[0]+window-t
            states[key]=history
        out.append({'id':e['id'],'allowed':allowed,'remaining':float(round(remaining,9)),'retry_after':float(round(retry,9))})
    return {'decisions':out,'summary':{'allowed':sum(d['allowed'] for d in out),'denied':sum(not d['allowed'] for d in out),'keys':len(states)}}

def _complete_limiter(actual,input_data,workdir,args):
    equivalent(actual,limiter_reference(input_data))


def _decision_map(actual, expected):
    from functional_tests.shared.records import RequirementNotObserved
    rows = actual['decisions']
    ids = [row['id'] for row in rows]
    if len(ids) != len(set(ids)) or set(ids) != {row['id'] for row in expected['decisions']}:
        raise RequirementNotObserved('A unique decision for every input id is required to observe this behavior')
    return {row['id']: row for row in rows}


def limiter(actual,input_data,workdir,args):
    fr=args.get('fr')
    if not fr:return _complete_limiter(actual,input_data,workdir,args)
    expected=limiter_reference(input_data)
    if fr=='FR-05':
        assert [d['id'] for d in actual['decisions']]==[d['id'] for d in expected['decisions']]
        return
    if fr in ('FR-01','FR-02','FR-03','FR-04','FR-07','FR-09'):
        # Ordering is FR-05; aggregate report values are public-contract checks.
        indexed=_decision_map(actual,expected)
        fields=('allowed','remaining','retry_after') if fr=='FR-04' else ('allowed','remaining')
        for wanted in expected['decisions']:
            equivalent({k:indexed[wanted['id']][k] for k in fields},{k:wanted[k] for k in fields})
