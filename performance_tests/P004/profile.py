"""Layered provider DAG, hook payloads and deterministic failure propagation."""
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal, contained_report

PROFILES=(
    Profile('hooks','Five-layer provider graph and twenty broadcasts',(100,250,500),default=True,unit='plugins',metadata={'target_seconds':3,'layers':5,'providers_per_consumer':5,'events':20}),
    Profile('failure','Lifecycle and later event failures',(125,250,500),unit='plugins',metadata={'target_seconds':None}),
    Profile('stress','Larger hook graph',(1000,),kind='stress',unit='plugins',metadata={'target_seconds':None,'stress':True}),
)
def _input(profile_id,size):
    width=max(1,size//5);plugins=[]
    for layer in range(5):
        for j in range(width):
            name=f'p{layer}_{j:05}'; prev=sorted({(j+d)%width for d in (0,1,3,7,11)})
            plugins.append({'name':name,'version':'1.0','entry_point':'inert.module:plugin','hooks':['pre_activate','activate','post_activate','on_event'],'provides':[{'name':name,'version':'1.0'}],'requires':[] if layer==0 else [{'name':f'p{layer-1}_{k:05}','version':'>=1.0,<2.0'} for k in prev],'hook_args':{'activate':{'label':name},'on_event':{'declared':True}}})
    failures={'p0_00000':{'activate':'planned lifecycle failure'},f'p4_{width-1:05}':{'on_event':'planned event failure'}} if profile_id=='failure' else {}
    return {'plugins':plugins,'events':[{'sequence':i,'payload':{'中文':[i,True,None]}} for i in range(20)],'failures':failures}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size)
    return Fixture([inp],metadata={'plugins':len(inp['plugins']),'edges':sum(len(p['requires']) for p in inp['plugins']),'events':20,'seed':seed})

def reference(inp):
    status={}; logs={}; order=[]; causes={}
    for p in sorted(inp['plugins'],key=lambda p:p['name']):
        name=p['name'];logs[name]=[];bad=[r['name'] for r in p['requires'] if status[r['name']]!='activated']
        if bad:status[name]='skipped';causes[name]='blocked';continue
        status[name]='activated'
        for hook in ('pre_activate','activate','post_activate'):
            if hook not in p['hooks']:continue
            failed=hook in inp['failures'].get(name,{})
            logs[name].append({'hook':hook,'result':'failed' if failed else 'ok','args':p['hook_args'].get(hook,{})})
            if failed: status[name]='failed';causes[name]=hook;break
        if status[name]=='activated':order.append(name)
    byname={p['name']:p for p in inp['plugins']}
    for event in inp['events']:
        for name in order:
            if status[name]!='activated':continue
            failed='on_event' in inp['failures'].get(name,{})
            logs[name].append({'hook':'on_event','result':'failed' if failed else 'ok','args':{'event':event,'declared':byname[name]['hook_args'].get('on_event',{})}})
            if failed:status[name]='failed';causes[name]='on_event'
    return {'activation_order':order,'status':status,'hook_log':logs,'cycles':[]},causes

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        expected,causes=reference(input_data)
        equal(result.get('activation_order'),expected['activation_order']);equal(result.get('status'),expected['status']);equal(result.get('cycles'),[])
        require(type(result.get('hook_log')) is dict and result['hook_log'].keys()==expected['hook_log'].keys())
        for name,entries in expected['hook_log'].items():
            contained_report(result['hook_log'][name],entries)
            for actual,wanted in zip(result['hook_log'][name],entries):equal(actual['args'],wanted['args'],'hook arguments must retain complete user JSON')
        diagnostics=result.get('diagnostics');require(type(diagnostics) is list)
        equal([(d['plugin'],d['level'],d['message']) for d in diagnostics],sorted((d['plugin'],d['level'],d['message']) for d in diagnostics))
        require(bool(diagnostics)==bool(causes),'missing or unsolicited failure diagnostics')
        for d in diagnostics:
            require(d['plugin'] in causes and d['level'] in ('error','warning') and type(d['message']) is str and bool(d['message'].strip()),'invalid diagnostic target/severity/cause')

def checker(profile_id,size,directory,metadata):return Checker()
