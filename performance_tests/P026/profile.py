from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check
from functional_tests.P026.checks import sign,check_token,reference,canonical
PROFILES=(Profile('primary','Issue and validate token pairs',(2500,5000,10000),default=True,unit='token pairs'),Profile('pressure','Original 10000 issue/validate pairs',(10000,),unit='token pairs',metadata={'original_target_seconds':10,'solve_calls_per_item':2}),Profile('payload','Whole issue/validate payload growth',(128,4096,65536),unit='canonical payload JSON bytes'),Profile('payload_limit','Near 1MiB decoded payload',(1048000,),unit='canonical payload JSON bytes'),Profile('replay','Seeded replay input and single-token verdict',(1000,10000,100000),unit='seeded jtis',stage_note='whole solve includes replay-seed construction; lookup-only is unobservable'),Profile('memory','One validate in a fresh process',(128,4096,65536),kind='memory',unit='canonical payload JSON bytes'))
KEYS={'k':'perf-test-secret-v1'}
def issue(i,bytes_count):
    payload={'i':i,'text':''};padding=bytes_count-len(canonical(payload));assert padding>=0, 'payload target is below the object minimum'
    payload['text']='x'*padding;assert len(canonical(payload))==bytes_count
    return {'operation':'issue','issue_kid':'k','keys':dict(KEYS),'payload':payload,'claims':{'sub':'u','iss':'perf','issued_at':'2026-01-01T00:00:00Z','not_before':'2026-01-01T00:00:00Z','expires_at':'2026-01-02T00:00:00Z','jti':f'j{i:08d}'}}
def validation(inp):
    token=sign({'alg':'HS256','kid':'k'},{'claims':inp['claims'],'data':inp['payload']},KEYS['k'])
    return {'operation':'validate','token':token,'keys':dict(KEYS),'clock':'2026-01-01T12:00:00Z'}
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    if profile_id=='replay':
        used=[f'j{i:08d}' for i in range(size)]
        calls=[dict(validation(issue(j,128)),used_jtis=used) for j in (0,size//2,size-1,size)]
        total=4
    elif profile_id=='memory':calls=[validation(issue(0,size))];total=1
    else:
        count=size if profile_id in ('primary','pressure') else 1;width=128 if profile_id in ('primary','pressure') else size
        def stream():
            for i in range(count):
                inp=issue(i,width);yield inp;yield validation(inp)
        calls=stream();total=2*count
    return Fixture(calls=calls,metadata={'call_count':total,'seed':seed,'canonical_payload_json_bytes':128 if profile_id in ('primary','pressure','replay') else size,'time_summed_per_solve':True,'constant_time_comparison_not_claimed':True})
def checker(profile_id,size,directory,metadata):return Check('P026',metadata['call_count'],directory,lambda i,x,o:check_token(o,x,directory))
