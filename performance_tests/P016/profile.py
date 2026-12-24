from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset
PROFILES=(Profile('primary','5000-role chains / request stream',(25000,50000,100000),default=True,unit='requests'),Profile('pressure','Original 100000 requests',(100000,),metadata={'original_target_seconds':5,'target_calibration':'uncalibrated'},unit='requests'),Profile('diamond','Diamond inheritance deduplication',(1000,10000,50000),unit='requests'),Profile('roles','Role-count growth at 10000 requests',(500,2500,5000),unit='roles'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    roles_count=size if profile_id=='roles' else 5000;groups=max(1,roles_count//10);requests=10000 if profile_id=='roles' else size
    roles=[];users=[]
    for g in range(groups):
        root=f'r{g:04d}_0'
        for k in range(10):
            parents=[] if k==0 else ([f'r{g:04d}_{j}' for j in range(1,9)] if profile_id=='diamond' and k==9 else [root] if profile_id=='diamond' else [f'r{g:04d}_{k-1}'])
            permissions=[{'action':'read','resources':[f'res:{g}:*'],'effect':'allow','conditions':{'op':'eq','left':{'attr':'group'},'right':g}}] if k==0 else []
            roles.append({'name':f'r{g:04d}_{k}','parents':parents,'permissions':permissions})
        users.append({'name':f'u{g:04d}','roles':[f'r{g:04d}_9']})
    inp={'policy':{'roles':roles,'users':users},'requests':[{'user':f'u{i%groups:04d}','action':'read','resource':f'res:{i%groups}:{i}','attributes':{'group':i%groups}} for i in range(requests)]}
    return Fixture(calls=[inp],metadata={'call_count':1,'roles':len(roles),'requests':requests,'effective_role_depth':10,'seed':seed})
def expected(inp):
    rows=[]
    for req in inp['requests']:
        g=req['attributes']['group'];rows.append({'user':req['user'],'action':'read','resource':req['resource'],'decision':'allow','reason':'explicit_allow','matched_rules':[{'role':f'r{g:04d}_0','permission_index':0,'action':'read','resource':f'res:{g}:*','effect':'allow','condition_result':True}]})
    return {'decisions':rows,'validation':{'errors':[],'warnings':[]}}
def checker(profile_id,size,directory,metadata):return Check('P016',1,directory,lambda i,x,o:subset(o,expected(x)))
