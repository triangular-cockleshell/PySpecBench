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

import random

def retry_reference(inp):
    p=inp['policy']; c=inp['circuit']; rng=random.Random(p['jitter_seed']) if 'jitter_seed' in p else None
    time=Fraction(0); states={}; ops=[]; logs=[]
    def log(key,event,op): logs.append({'time':round(float(time),9),'key':key,'event':event,'operation':op})
    for op in inp['operations']:
        time=max(time,Fraction(op.get('not_before_seconds',0))); key=op['circuit_key']
        s=states.setdefault(key,{'state':'closed','failures':0,'opened':Fraction(0)})
        attempts=[]
        if s['state']=='open' and time<s['opened']+Fraction(c['cooldown_seconds']):
            ops.append({'id':op['id'],'status':'circuit_open','attempts':[]});continue
        if s['state']=='open': s['state']='half-open';log(key,'half-open',op['id'])
        delay=Fraction(0)
        for k,outcome in enumerate(op['outcomes'][:p['max_attempts']],1):
            result=outcome['result']; attempts.append({'index':k,'time':round(float(time),9),'outcome':result,'delay':round(float(delay),9)})
            if result=='success':
                s['failures']=0
                if s['state']=='half-open': log(key,'close',op['id'])
                s['state']='closed'; status='success';break
            s['failures']+=1
            if s['state']=='half-open' or s['failures']>=c['failure_threshold']:
                log(key,'reopen' if s['state']=='half-open' else 'open',op['id'])
                s['state']='open';s['opened']=time;status='circuit_open';break
            if result.split(':',1)[1] not in p['retryable_errors']: status='failed';break
            if k==p['max_attempts'] or k==len(op['outcomes']): status='exhausted';break
            nominal=Fraction(p['base_delay_seconds'])*(2**(k-1) if p['backoff']=='exponential' else 1)
            nominal=min(nominal,Fraction(p['max_delay_seconds']))
            if rng is not None: nominal*=Fraction(rng.random())
            delay=max(nominal,Fraction(outcome.get('retry_after_seconds') or 0));time+=delay
        ops.append({'id':op['id'],'status':status,'attempts':attempts})
    return {'operations':ops,'circuit_log':logs}

def _complete_retries(actual,input_data,workdir,args): equivalent(actual,retry_reference(input_data))


def _operation_map(actual, want):
    from functional_tests.shared.records import RequirementNotObserved
    ids=[o['id'] for o in actual['operations']]
    if len(ids)!=len(set(ids)) or set(ids)!={o['id'] for o in want['operations']}:
        raise RequirementNotObserved('A unique operation report for every input operation is required')
    return {o['id']:o for o in actual['operations']}


def retries(actual,input_data,workdir,args):
    from functional_tests.shared.records import RequirementNotObserved
    fr=args.get('fr')
    if not fr:return _complete_retries(actual,input_data,workdir,args)
    want=retry_reference(input_data)
    if fr=='FR-10':
        equivalent(actual['circuit_log'],want['circuit_log']); return
    indexed=_operation_map(actual,want)
    if fr=='FR-09':
        equivalent(actual['operations'],want['operations']); return
    if fr in ('FR-01','FR-03','FR-05','FR-06','FR-07'):
        probe_ids={e['operation'] for e in want['circuit_log'] if e['event']=='half-open'}
        for wanted in want['operations']:
            got=indexed[wanted['id']]
            if fr=='FR-06' and wanted['status']!='circuit_open':continue
            if fr=='FR-07' and wanted['id'] not in probe_ids:continue
            if fr=='FR-05':
                assert (got['status']=='circuit_open')==(wanted['status']=='circuit_open')
                assert len(got['attempts'])==len(wanted['attempts'])
            else:
                assert got['status']==wanted['status']
                equivalent([a['outcome'] for a in got['attempts']],[a['outcome'] for a in wanted['attempts']],0)
            if fr=='FR-01':
                equivalent([a['index'] for a in got['attempts']],[a['index'] for a in wanted['attempts']],0)
        return
    if fr in ('FR-02','FR-04','FR-08'):
        observed=0
        for wanted in want['operations']:
            got=indexed[wanted['id']]
            if len(got['attempts'])!=len(wanted['attempts']):
                raise RequirementNotObserved('Attempt sequence is incomplete; scheduling field cannot be attributed')
            source=next(o for o in input_data['operations'] if o['id']==wanted['id'])
            for index,(a,b) in enumerate(zip(got['attempts'],wanted['attempts'])):
                if fr=='FR-04' and (index==0 or source['outcomes'][index-1].get('retry_after_seconds') is None):continue
                field='time' if fr=='FR-08' else 'delay'
                equivalent(a[field],b[field]);observed+=1
        if fr=='FR-04' and not observed:
            raise RequirementNotObserved('No scheduled retry with a hint was reported')
        if fr=='FR-04':
            # A hint on an actual terminal success is not post-operation idle.
            for previous,following in zip(input_data['operations'],input_data['operations'][1:]):
                reported=indexed[previous['id']]['attempts']
                following_attempts=indexed[following['id']]['attempts']
                if not reported or not following_attempts:continue
                last_index=len(reported)-1
                if last_index>=len(previous['outcomes']):continue
                outcome=previous['outcomes'][last_index]
                if outcome['result']=='success' and outcome.get('retry_after_seconds') is not None:
                    equivalent(following_attempts[0]['time'],max(reported[-1]['time'],following.get('not_before_seconds',0)))
