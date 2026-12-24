"""Exact-rational limiter oracle; complete decisions are checked outside the solve timer."""
from collections import deque
from fractions import Fraction
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, contained_report, require

PROFILES=(
    Profile('token','Token buckets, 100 requests per key',(50000,100000,200000),default=True,unit='events',metadata={'target_seconds':None,'events_per_key':100}),
    Profile('sliding','Sliding windows, 100 requests per key',(50000,100000,200000),unit='events',metadata={'target_seconds':None,'events_per_key':100}),
    Profile('fixed_keys','Long histories with a fixed key population',(10000,50000,100000),unit='events',metadata={'target_seconds':None,'keys':100}),
    Profile('burst_stress','Same-time requests and burst disabled',(2000000,),kind='stress',unit='events',metadata={'target_seconds':None,'stress':True}),
)
def _input(profile_id,size):
    keys=max(1,size//100) if profile_id in ('token','sliding') else min(size,100)
    events=[{'id':f'e{i:08}','key':f'k{i%keys:05}','timestamp_ms':(i//keys)*20 if profile_id!='burst_stress' else (i//(keys*10))*100} for i in range(size)]
    mode='sliding_window' if profile_id in ('sliding','fixed_keys') else 'token_bucket'
    return {'mode':mode,'events':events,**({'capacity':5,'refill_per_second':10,'burst':profile_id!='burst_stress'} if mode=='token_bucket' else {'window_seconds':1,'max_requests':10})}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});return Fixture([_input(profile_id,size)],metadata={'events':size,'seed':seed})

def reference(inp):
    state={};out=[];allowed_count=0
    for _,ev in sorted(enumerate(inp['events']),key=lambda p:(p[1]['timestamp_ms'],p[0])):
        key=ev.get('key',None); t=Fraction(ev['timestamp_ms'])/1000
        if inp['mode']=='token_bucket':
            cap=Fraction(inp['capacity'] if inp.get('burst',True) else 1);rate=Fraction(inp['refill_per_second'])
            last,tokens=state.get(key,(t,cap));tokens=min(cap,tokens+(t-last)*rate);allow=tokens>=1
            if allow:tokens-=1
            retry=0 if allow else (1-tokens)/rate;remaining=tokens;state[key]=(t,tokens)
        else:
            q=state.setdefault(key,deque());window=Fraction(inp['window_seconds'])
            while q and q[0]<=t-window:q.popleft()
            allow=len(q)<inp['max_requests']
            if allow:q.append(t)
            remaining=inp['max_requests']-len(q);retry=0 if allow else q[0]+window-t
        allowed_count+=allow
        out.append({'id':ev['id'],'allowed':allow,'remaining':float(round(remaining,9)),'retry_after':float(round(retry,9))})
    return {'decisions':out,'summary':{'allowed':allowed_count,'denied':len(out)-allowed_count,'keys':len(state)}}

class Checker(BaseChecker):
    def check(self,index,input_data,result):contained_report(result,reference(input_data),numeric_tolerance=1e-9)
def checker(profile_id,size,directory,metadata):return Checker()
