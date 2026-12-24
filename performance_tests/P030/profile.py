from copy import deepcopy
from datetime import datetime,timezone,timedelta
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

PROFILES=[Profile('create_eviction','Creation with per-user eviction',(25000,50000,100000),default=True,unit='creates'),
          Profile('lookup','Bound returned tokens in a fresh measurement worker',(25000,50000,100000))]
BASE=datetime(2026,1,1,tzinfo=timezone.utc)


def stamp(seconds):return (BASE+timedelta(seconds=seconds)).isoformat().replace('+00:00','Z')
def instant(value):
    # This parser consumes subject output as well as trusted fixture timestamps.
    # Invalid returned text is a contract failure, not an evaluator exception.
    try:
        require(type(value) is str,'Session timestamp must be text')
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        require(parsed.tzinfo is not None,'Session timestamp must include an offset')
        return parsed.astimezone(timezone.utc)
    except (ValueError,OverflowError) as error:
        raise AssertionError('Invalid session timestamp: '+str(value)) from error
def config(seed,cap=5):return {'ttl_seconds':3600,'idle_timeout_seconds':900,'max_sessions_per_user':cap,'seed':seed}


def create_input(size,seed,unique=False):
    users=size if unique else 10000 if size>=10000 else max(1,size//10)
    return {'now':stamp(200),'config':config(seed,1 if unique else 5),
            'operations':[{'op':'create','user_id':f'u{i%users:08d}','metadata':{},'at':stamp(i//users)} for i in range(size)]}


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES});metadata={'profile_id':profile_id,'size':size,'seed':seed}
    if profile_id=='create_eviction':return Fixture([create_input(size,seed)],metadata=metadata)
    def calls():
        require('_prepared' in metadata,'Token-bound lookup requires validated preparation')
        prior=metadata['_prepared'];tokens=[r['token'] for r in prior['results']];known=set(tokens);ops=[]
        for i in range(size):
            token=tokens[i] if i%2==0 else f'__perf_unknown_{i}'
            while i%2 and token in known:token+='x'
            ops.append({'op':'validate','token':token,'at':stamp(100)})
        yield {'now':stamp(200),'config':config(seed,1),'initial_sessions':deepcopy(prior['sessions']),
               'issuance_state':deepcopy(prior['issuance_state']),'operations':ops}
    return Fixture(calls(),preparation_calls=[create_input(size,seed,True)],metadata=metadata)


def validate_creations(source,result):
    equal(len(result['results']),len(source['operations']));equal(len(result['sessions']),len(source['operations']))
    equal(result['issuance_state']['next_sequence'],len(source['operations']))
    inventory={s['session_id']:s for s in result['sessions']};equal(len(inventory),len(result['sessions']))
    active={};audit=[];tokens=set()
    for sequence,(op,out) in enumerate(zip(source['operations'],result['results'])):
        require(type(out['token']) is str and out['token'] and out['token'] not in tokens);tokens.add(out['token'])
        sid=out['session_id'];require(sid in inventory);session=inventory[sid];user=op['user_id'];held=active.setdefault(user,[])
        evicted=None
        if len(held)>=source['config']['max_sessions_per_user']:
            evicted=held.pop(0);require(inventory[evicted]['revoked'] is True)
            audit.append({'op':'create','session_id':evicted,'user_id':user,'at':op['at'],'outcome':'evicted'})
        held.append(sid);outcome='evicted' if evicted is not None else 'ok'
        contained_report(out,{'op':'create','session_id':sid,'outcome':outcome,'reason':None})
        contained_report(session,{'user_id':user,'token_sequence':sequence})
        equal(instant(session['created_at']),instant(op['at']));equal(instant(session['last_active_at']),instant(op['at']))
        equal(instant(session['expires_at']),instant(op['at'])+timedelta(seconds=3600))
        audit.append({'op':'create','session_id':sid,'user_id':user,'at':op['at'],'outcome':outcome})
    for held in active.values():
        for sid in held:require(inventory[sid]['revoked'] is False)
    equal(len(result['audit']),len(audit))
    for observed,want in zip(result['audit'],audit):
        contained_report(observed,{k:v for k,v in want.items() if k!='at'});equal(instant(observed['at']),instant(want['at']))
    assert_no_plaintext_tokens(result,tokens,source)


def assert_no_plaintext_tokens(result,tokens,source):
    """Exclude caller-owned metadata, but inspect all persisted system/audit data.

    Tokens and digest encodings are implementation choices. This check rejects
    observable plaintext leakage without prescribing a hash algorithm or
    rejecting legitimate metadata whose value happens to equal an issued token.
    """
    identity_values={op.get('user_id') for op in source.get('operations',[]) if type(op.get('user_id')) is str}
    from performance_tests.shared.jsonutil import json_bytes
    caller_metadata={json_bytes(op.get('metadata',{})) for op in source.get('operations',[]) if op.get('op')=='create'}
    caller_metadata.update(json_bytes(row['metadata']) for row in source.get('initial_sessions',[]) if 'metadata' in row)
    for row in source.get('initial_sessions',[]):
        identity_values.update(row[k] for k in ('session_id','user_id') if type(row.get(k)) is str)
    def visit(value,field=None):
        if type(value) is str:
            if field in ('user_id','session_id') and value in identity_values:return
            # Exact-value matching prevents short opaque tokens from falsely
            # matching timestamps, IDs, labels or legitimate input identities.
            # Digest encoding is not prescribed. Even a one-character token
            # may occur inside a correct digest; substring matches would turn
            # valid hashes into false failures. Structured wrappers are walked
            # recursively, but opaque wrapped strings need separate evidence.
            require(value not in tokens,'Issued plaintext token leaked into inventory/audit system data')
        elif type(value) is list:
            for item in value:visit(item)
        elif type(value) is dict:
            for key,item in value.items():
                if key=='metadata' and type(item) is dict and json_bytes(item) in caller_metadata:continue
                visit(key);visit(item,key)
    for row in result['sessions']:visit(row)
    # Metadata exclusions apply to caller-owned metadata containers, including
    # an explicitly echoed audit metadata field, not arbitrary system strings.
    visit(result['audit'])


class Checker(Checked):
    def check_preparation(self,index,source,result):
        self.prepare_accept(index,source,result);validate_creations(source,result);self.metadata['_prepared']=deepcopy(result)
    def check(self,index,source,result):
        self.accept(index,source,result)
        if self.metadata['profile_id']=='create_eviction':
            validate_creations(source,result);self.metadata['_created']=deepcopy(result);return
        self.compare_validations(source,result,self.metadata['_prepared'])
    def compare_validations(self,source,result,prior):
        sessions={s['session_id']:deepcopy(s) for s in prior['sessions']};ids={r['token']:r['session_id'] for r in prior['results']}
        equal(result['issuance_state']['next_sequence'],len(sessions));equal(len(result['sessions']),len(sessions));equal(len(result['audit']),len(source['operations']))
        for op,out,event in zip(source['operations'],result['results'],result['audit']):
            sid=ids.get(op['token']);known=sid is not None;passed=known and not sessions[sid]['revoked']
            reason=None if passed else 'revoked' if known else 'not_found'
            contained_report(out,{'op':'validate','session_id':sid,'valid':passed,'reason':reason,'token':None})
            if passed:
                equal(out['outcome'],'ok');sessions[sid]['last_active_at']=op['at']
            elif known:equal(out['outcome'],'invalid')
            else:equal(out['outcome'],'not_found')
            contained_report(event,{'op':'validate','session_id':sid,'user_id':sessions[sid]['user_id'] if known else None,'outcome':out['outcome']})
            equal(instant(event['at']),instant(op['at']))
        equal({s['session_id'] for s in result['sessions']},set(sessions))
        for session in result['sessions']:
            want=sessions[session['session_id']]
            for field in ('created_at','expires_at','last_active_at'):equal(instant(session[field]),instant(want[field]))
            contained_report(session,{k:want[k] for k in ('user_id','revoked','token_sequence','token_digest')})
        assert_no_plaintext_tokens(result,set(ids),source)
    def verification_calls(self):
        if self.metadata['profile_id']!='create_eviction':return ()
        prior=self.metadata['_created']
        return [{'now':stamp(200),'config':config(self.metadata['seed']),'initial_sessions':deepcopy(prior['sessions']),
                 'issuance_state':deepcopy(prior['issuance_state']),
                 'operations':[{'op':'validate','token':row['token'],'at':stamp(100)} for row in prior['results']]}]
    def check_verification(self,index,source,result):
        from performance_tests.P030.contracts import validate_output
        equal(index,self.verified);validate_output(result,source,self.directory);self.verified+=1
        self.compare_validations(source,result,self.metadata['_created'])
    def finish(self):
        super().finish();equal(self.prepared,1 if self.metadata['profile_id']=='lookup' else 0)
        equal(self.verified,1 if self.metadata['profile_id']=='create_eviction' else 0)


def checker(profile_id,size,directory,metadata):return Checker('P030',directory,metadata)
