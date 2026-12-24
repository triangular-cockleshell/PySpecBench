from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset,equal
from functional_tests.P024.checks import reference
PROFILES=(Profile('primary','Referenced linear workflow',(2500,5000,10000),default=True,unit='steps'),Profile('pressure','Original 10000-step chain',(10000,),metadata={'original_target_seconds':5,'target_calibration':'uncalibrated'},unit='steps'),Profile('star','Concurrent fan-out graph',(1000,5000,10000),unit='steps'),Profile('diamond','Sparse multi-parent DAG',(1000,5000,10000),unit='steps'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    steps=[]
    for i in range(size):
        deps=[] if i==0 else [f's{i-1:08d}'] if profile_id not in ('star','diamond') else ['s00000000'] if profile_id=='star' else [f's{j:08d}' for j in range(max(0,i-2),i)]
        row={'id':f's{i:08d}','depends_on':deps,'duration_ticks':1,'output':{'n':i},'retries':0,'on_failure':'fail_workflow'}
        if i and profile_id not in ('star','diamond'):row['condition']={'op':'eq','left':{'ref':{'step_id':f's{i-1:08d}','path':['n']}},'right':i-1}
        steps.append(row)
    inp={'workflow':{'name':'perf-'+profile_id,'steps':steps},'options':{'render_report':False}}
    return Fixture(calls=[inp],metadata={'call_count':1,'steps':size,'edges':sum(len(s['depends_on']) for s in steps),'seed':seed})
def checker(profile_id,size,directory,metadata):
    def verify(i,inp,out):
        want=expected(inp);equal(out['results'],want['results']);subset({k:v for k,v in out.items() if k!='results'},{k:v for k,v in want.items() if k!='results'})
    return Check('P024',1,directory,verify)

def expected(inp):
    """Closed-form independent oracle for these successful one-tick DAGs."""
    definitions=inp['workflow']['steps'];ends={};steps=[];events=[];results={}
    for s in definitions:
        start=max((ends[d] for d in s['depends_on']),default=0);end=start+1;ends[s['id']]=end
        steps.append({'id':s['id'],'status':'succeeded','reason':None,'condition_result':True,'attempts':1,'start_tick':start,'end_tick':end});results[s['id']]=s['output']
        events.extend([(start,1,s['id'],'started'),(end,0,s['id'],'succeeded')])
    events.sort()
    return {'status':'completed','total_ticks':max(ends.values()),'steps':steps,'results':results,'log':[{'tick':t,'step_id':k,'event':event,'detail':'attempt:1'} for t,_,k,event in events],'warnings':[],'report':None}
