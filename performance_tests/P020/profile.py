from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset
from functional_tests.P020.checks import reference
PROFILES=(Profile('primary','Staggered one-tick jobs',(2500,5000,10000),default=True,unit='jobs'),Profile('pressure','Original 10000 jobs /1000 ticks',(10000,),metadata={'original_target_seconds':5,'target_calibration':'uncalibrated'},unit='jobs'),Profile('pending','Long pending queues and 1000 ticks',(1000,5000,10000),unit='jobs'),Profile('weighted','Weighted quota and FIFO ledger',(1000,5000,10000),unit='jobs'),Profile('strict','Strict-priority queue ledger',(1000,5000,10000),unit='jobs'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    assert size%10==0;pending=profile_id=='pending';ticks=1000 if pending else size//10
    tenants=[{'tenant_id':f't{k:02d}','priority':k,'weight':1+(k%3)*.5 if profile_id=='weighted' else 1.0} for k in range(10)]
    jobs=[{'job_id':f'j{i:08d}','tenant_id':f't{i%10:02d}','submit_tick':0 if pending else i//10,'duration_ticks':100 if pending else 1,'demand_per_tick':1,'deadline_tick':None} for i in range(size)]
    cfg={'ticks':ticks,'resources_per_tick':100 if pending else 10,'policy':'weighted_fair' if profile_id=='weighted' else 'strict_priority' if profile_id=='strict' else 'fair_share','starvation_threshold_ticks':100,'job_ttl_ticks':None}
    return Fixture(calls=[{'config':cfg,'tenants':tenants,'jobs':jobs}],metadata={'call_count':1,'ticks':ticks,'seed':seed,'returned_ledger_in_total_peak':True})
def checker(profile_id,size,directory,metadata):return Check('P020',1,directory,lambda i,x,o:subset(o,reference(x)))
