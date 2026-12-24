"""Retry/circuit semantics from a separate exact rational simulation and prescribed RNG."""
import random
from fractions import Fraction
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, contained_report

PROFILES=(
    Profile('mixed','Mostly immediate successes with retries and exhaustions',(50000,100000,200000),default=True,unit='operations',metadata={'target_seconds':None,'cycle_success_first':16,'cycle_success_third':3,'cycle_exhausted_ten':1,'cycle_length':20}),
    Profile('circuit','Open/blocked/half-open/reopen transitions',(10000,50000,100000),unit='operations',metadata={'target_seconds':None}),
    Profile('hints','Retry hints above capped seeded backoff',(10000,50000,100000),unit='operations',metadata={'target_seconds':None}),
    Profile('retry_stress','Every admitted operation exhausts ten attempts',(2000000,),kind='stress',unit='operations',metadata={'target_seconds':None,'stress':True}),
)
def _input(profile_id,size,seed):
    ops=[];keys=max(1,size//100)
    for i in range(size):
        slot=(i//keys)%20
        outcomes=[{'result':'success'}] if slot<16 else ([{'result':'error:TEMP'},{'result':'error:TEMP'},{'result':'success'}] if slot<19 else [{'result':'error:TEMP'}]*10)
        op={'id':f'op{i:09}','circuit_key':f'k{i%keys:05}','outcomes':outcomes}
        if profile_id=='circuit':
            op['circuit_key']='shared';op['not_before_seconds']=(i//2)*2
            op['outcomes']=[{'result':'error:FATAL'}] if i%4 in (0,1,3) else [{'result':'success'}]
        elif profile_id=='hints':op['outcomes']=[{'result':'error:TEMP','retry_after_seconds':.01},{'result':'error:TEMP','retry_after_seconds':.02},{'result':'success'}]
        elif profile_id=='retry_stress':op['outcomes']=[{'result':'error:TEMP'}]*10
        ops.append(op)
    return {'operations':ops,'policy':{'max_attempts':10,'backoff':'exponential','base_delay_seconds':.001,'max_delay_seconds':.008,'retryable_errors':['TEMP'],'jitter_seed':seed},'circuit':{'failure_threshold':1 if profile_id=='circuit' else (size*10+1 if profile_id=='retry_stress' else 12),'cooldown_seconds':1,'half_open_max_probes':1}}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size,seed)
    return Fixture([inp],metadata={'operations':size,'supplied_outcomes':sum(len(op['outcomes']) for op in inp['operations']),'seed':seed})

def _simulate(inp,log):
    policy=inp['policy'];circuit=inp['circuit'];rng=random.Random(policy['jitter_seed']);now=Fraction(0);states={}
    def entry(event,key,op):log.append({'event':event,'key':key,'operation':op,'time':float(round(now,9))})
    for op in inp['operations']:
        key=op['circuit_key'];state=states.setdefault(key,{'mode':'closed','failures':0,'opened':Fraction(0)});now=max(now,Fraction(op.get('not_before_seconds',0)));attempts=[]
        if state['mode']=='open':
            if now<state['opened']+Fraction(circuit['cooldown_seconds']):
                yield {'id':op['id'],'status':'circuit_open','attempts':[]};continue
            state['mode']='half';entry('half-open',key,op['id'])
        delay=Fraction(0);status=None
        for j,outcome in enumerate(op['outcomes'][:policy['max_attempts']],1):
            now+=delay;attempts.append({'index':j,'time':float(round(now,9)),'delay':float(round(delay,9)),'outcome':outcome['result']})
            if outcome['result']=='success':
                state['failures']=0;status='success'
                if state['mode']=='half':state['mode']='closed';entry('close',key,op['id'])
                break
            state['failures']+=1
            if state['mode']=='half' or state['failures']>=circuit['failure_threshold']:
                event='reopen' if state['mode']=='half' else 'open';state['mode']='open';state['opened']=now;entry(event,key,op['id']);status='circuit_open';break
            if outcome['result'][6:] not in policy['retryable_errors']:status='failed';break
            if j>=policy['max_attempts'] or j>=len(op['outcomes']):status='exhausted';break
            nominal=Fraction(policy['base_delay_seconds'])*(2**(j-1) if policy['backoff']=='exponential' else 1)
            delay=max(min(nominal,Fraction(policy['max_delay_seconds']))*Fraction(rng.random()),Fraction(outcome.get('retry_after_seconds') or 0))
        yield {'id':op['id'],'status':status,'attempts':attempts}

def reference(inp):
    log=[];outputs=list(_simulate(inp,log));return {'operations':outputs,'circuit_log':log}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        require(type(result) is dict and type(result.get('operations')) is list and len(result['operations'])==len(input_data['operations']))
        log=[]
        for actual,expected in zip(result['operations'],_simulate(input_data,log)):contained_report(actual,expected,numeric_tolerance=1e-9)
        contained_report(result.get('circuit_log'),log,numeric_tolerance=1e-9)
def checker(profile_id,size,directory,metadata):return Checker()
