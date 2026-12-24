from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset
from functional_tests.P023.checks import reference
PROFILES=(Profile('primary','Ten attempts per queued job',(2500,5000,10000),default=True,unit='jobs'),Profile('pressure','Optional 50000-job retry target',(50000,),metadata={'target_seconds':None,'target_calibration':'uncalibrated'},unit='jobs'),Profile('backoff','Sparse event boundaries at long delays',(1000,1000000,1000000000000),unit='backoff ticks'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    sparse=profile_id=='backoff';n=32 if sparse else size;workers=32 if sparse else min(100,n)
    inp={'config':{'concurrency':workers,'max_retries':1 if sparse else 9,'backoff_base_ticks':size if sparse else 0,'backoff_factor':2.0,'max_backoff_ticks':size if sparse else 0,'max_ticks':None},'tasks':[{'task_id':f't{i:08d}','priority':1,'handler':'informational','duration_ticks':1,'behavior':{'fail_first_n':1 if sparse else 9}} for i in range(n)]}
    return Fixture(calls=[inp],metadata={'call_count':1,'jobs':n,'attempts':n*(2 if sparse else 10),'workers':workers,'seed':seed,'histories_in_total_peak':True})
def expected(inp):
    cfg=inp['config'];sparse=cfg['backoff_base_ticks']!=0;n=len(inp['tasks']);workers=cfg['concurrency'];attempts=2 if sparse else 10;rows=[]
    for i,t in enumerate(inp['tasks']):
        history=[]
        for a in range(1,attempts+1):
            start=(0 if a==1 else cfg['backoff_base_ticks']+1) if sparse else (i//workers)*10+a-1
            end=start+1;last=a==attempts
            history.append({'attempt':a,'start_tick':start,'end_tick':end,'outcome':'success' if last else 'failure','retry_at_tick':None if last else end+(cfg['backoff_base_ticks'] if sparse else 0)})
        rows.append({'task_id':t['task_id'],'status':'completed','reason':None,'attempts':history})
    ticks=cfg['backoff_base_ticks']+2 if sparse else ((n+workers-1)//workers)*10
    return {'results':rows,'stats':{'submitted':n,'completed':n,'dead_lettered':0,'pending':0,'total_attempts':n*attempts,'total_ticks':ticks,'queue_drain_tick':ticks}}
def checker(profile_id,size,directory,metadata):return Check('P023',1,directory,lambda i,x,o:subset(o,expected(x)))
