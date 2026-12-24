"""Single-command solve sequences with independently verified fixed crypto bytes."""
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

EVIDENCE={'actual_kdf_parameters':'independent_fixed_format_authentication_after_return',
          'kdf_invocation_count':'unknown','list_without_decryption':'unknown',
          'ciphertext_payload_size':'independent_fixed_format_ciphertext_bytes',
          'security_gate':'PBKDF2-HMAC-SHA256/AES-256-GCM actual bytes verified outside timing; internal invocation count remains audit evidence'}
PROFILES=[Profile('put_get','Cumulative real command boundaries',(128,256,512),default=True,unit='keys',timeout_seconds=1800,metadata=EVIDENCE),
          Profile('ten_thousand','Original ten-thousand-key scale',(10000,),kind='stress',timeout_seconds=7200,metadata=dict(EVIDENCE,workload_class='stress')),
          Profile('store_get_memory','Fresh-worker get of prepared store',(128,256,512),kind='memory',timeout_seconds=1800,metadata=dict(EVIDENCE,memory_scope='total process observation')),
          Profile('list','List prepared encrypted store',(128,256,512),timeout_seconds=1800,metadata=EVIDENCE),
          Profile('rotate','Rotate prepared encrypted store',(128,256,512),timeout_seconds=1800,metadata=EVIDENCE)]
PASS='trusted-profile-passphrase';NEW_PASS='trusted-profile-new-passphrase'


def value(i):return (f'value-{i:08d}|'+'x'*4096)[:4096]
def command(name,**extra):return dict({'command':name,'store_path':'vault.bin','passphrase':PASS,'kdf':{'iterations':None,'salt':None}},**extra)


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES});metadata={'profile_id':profile_id,'size':size,**EVIDENCE}
    prep=[command('init')]
    if profile_id not in ('put_get','ten_thousand'):prep += [command('put',key=f'k{i:08d}',value=value(i)) for i in range(size)]
    if profile_id in ('put_get','ten_thousand'):
        calls=(command('put',key=f'k{i:08d}',value=value(i)) if i<size else command('get',key=f'k{i-size:08d}') for i in range(2*size));metadata['expected_calls']=2*size
    elif profile_id=='store_get_memory':calls=[command('get',key=f'k{size-1:08d}')];metadata['expected_calls']=1
    else:calls=[command(profile_id,**({'new_passphrase':NEW_PASS} if profile_id=='rotate' else {}))];metadata['expected_calls']=1
    metadata['expected_preparation']=len(prep)
    return Fixture(calls,preparation_calls=prep,metadata=metadata)


class Checker(Checked):
    def check_preparation(self,index,source,result):
        self.prepare_accept(index,source,result);require(result['ok'] is True)
    def list_check(self,result):
        n=self.metadata['size'];rows=result['result']['keys'];equal(result['result']['count'],n);equal(len(rows),n)
        for i,row in enumerate(rows):
            from functional_tests.P033.format_oracle import canonical
            contained_report(row,{'key':f'k{i:08d}','modified_at':i+1,
                                  'payload_size_bytes':len(canonical(value(i)))})
    def check(self,index,source,result):
        self.accept(index,source,result);require(result['ok'] is True)
        if source['command']=='get':equal(result['result']['value'],value(int(source['key'][1:])))
        elif source['command']=='list':self.list_check(result)
    def verification_calls(self):
        if self.metadata['profile_id']=='rotate':
            return [command('get',key=f'k{i:08d}',passphrase=NEW_PASS) for i in range(self.metadata['size'])]+[command('list',passphrase=NEW_PASS)]
        return [command('list')]
    def check_verification(self,index,source,result):
        from functional_tests.P033.contracts import validate_output
        equal(index,self.verified);validate_output(result,source,self.directory);self.verified+=1
        if source['command']=='list':self.list_check(result)
        else:equal(result['result']['value'],value(int(source['key'][1:])))
    def finish(self):
        super().finish();equal(self.prepared,self.metadata['expected_preparation'])
        equal(self.verified,self.metadata['size']+1 if self.metadata['profile_id']=='rotate' else 1)
        from functional_tests.P033.format_oracle import inspect_file
        n=self.metadata['size'];password=NEW_PASS if self.metadata['profile_id']=='rotate' else PASS
        expected={f'k{i:08d}':value(i) for i in range(n)}
        inspect_file(self.directory,'vault.bin',password,expected_values=expected,expected_iterations=200000,
                     expected_revisions={f'k{i:08d}':i+1 for i in range(n)},expected_next_revision=n+1)


def checker(profile_id,size,directory,metadata):return Checker('P033',directory,metadata,metadata['expected_calls'])
