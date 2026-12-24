from datetime import datetime,timedelta,timezone
from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset
from functional_tests.P017.checks import reference
PROFILES=(Profile('primary','Retention buckets and full dependencies',(25000,50000,100000),default=True,unit='snapshots'),Profile('pressure','Original 100000 snapshots /20 rules',(100000,),unit='snapshots',metadata={'original_target_seconds':5,'target_calibration':'uncalibrated'}),Profile('dst','Frozen New York calendar buckets',(10000,50000,100000),unit='snapshots'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    base=datetime(2020,1,1,tzinfo=timezone.utc);snaps=[]
    for i in range(size):
        full=i//10*10
        snaps.append({'snapshot_id':f's{i:08d}','timestamp':(base+timedelta(hours=i)).isoformat(),'type':'full' if i%10==0 else 'incremental','depends_on':None if i%10==0 else f's{full:08d}','protected':i%997==0,'size_bytes':100+i%100})
    configs=[('keep_last_n','n',[10,50,100,500]),('keep_younger_than_days','days',[1,2,7,30]),('keep_one_per_day_for_days','days',[1,7,30,90]),('keep_one_per_week_for_weeks','weeks',[1,4,12,52]),('keep_one_per_month_for_months','months',[1,3,6,12])]
    policies=[{'policy_id':f'p{k}','rules':[{'type':typ,key:v,'rule_id':f'r{k}_{j}'} for j,v in enumerate(values)]} for k,(typ,key,values) in enumerate(configs)]
    inp={'now':(base+timedelta(hours=size)).isoformat(),'bucket_timezone':'America/New_York' if profile_id=='dst' else 'UTC','snapshots':snaps,'policies':policies}
    return Fixture(calls=[inp],metadata={'call_count':1,'snapshots':size,'rules':20,'incremental_dependency_depth':1,'tzdata':'2026.5','seed':seed})
def checker(profile_id,size,directory,metadata):return Check('P017',1,directory,lambda i,x,o:subset(o,reference(x)))
