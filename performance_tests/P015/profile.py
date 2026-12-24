from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset,equal
from functional_tests.P015.checks import reference
PROFILES=(Profile('primary','Structured changelog', (2500,5000,10000),default=True,unit='source lines'),Profile('pressure','Original 10000-line target',(10000,),unit='source lines',metadata={'original_target_seconds':2}),Profile('diagnostics','Duplicate headings and malformed dates',(1000,5000,10000),unit='source lines'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    assert size>=10 and size%10==0
    lines=[]
    for i in range(size//10):
        token=f'v{i:06d}'
        if profile_id=='diagnostics' and i%3==1:token=f'v{i-1:06d}'
        date='2026-01-01' if profile_id!='diagnostics' or i%3!=2 else '2026-02-30'
        lines.extend([f'## [{token}] - {date}','version note','### Added',f'- item {i}','\t- child','### Fixed','* fix','```txt','## [ignored] - bad','```'])
    inp={'markdown':'\n'.join(lines)+'\n'}
    return Fixture(calls=[inp],metadata={'call_count':1,'source_lines':size,'seed':seed,'oracle':'source-line template parser'})
def checker(profile_id,size,directory,metadata):
    def verify(i,inp,out):
        want=reference(inp);subset(out,want);equal(out['links'],want['links'])
    return Check('P015',1,directory,verify)
