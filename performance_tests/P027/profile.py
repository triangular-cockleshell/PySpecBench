"""Whole-solve file-backed workloads. Preparation and physical audits are untimed."""
from pathlib import Path
from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,equal,subset
from functional_tests.P027.checks import snapshot_checksum
from functional_tests.P027.fault_checks import inspect_layout
PROFILES=(Profile('primary','Whole solve puts then gets',(5000,10000,20000),default=True,unit='keys'),Profile('pressure','Optional 100000 puts plus100000 gets',(100000,),unit='keys',metadata={'target_seconds':None}),Profile('open','Whole solve empty-operations reopen',(1000,5000,10000),unit='physical records'),Profile('open_pressure','Optional 100000-record reopen',(100000,),unit='physical records',metadata={'target_seconds':None}),Profile('compact','Whole open+compact with obsolete/deleted records',(1000,5000,10000),unit='physical records',stage_note='whole solve includes open; compact-only unobservable'),Profile('compact_pressure','Optional 100000-record compact scale',(100000,),unit='physical records',metadata={'target_seconds':None,'target_stage_observable':False},stage_note='whole open+compact'),Profile('export','Whole open+export including canonical digest',(1000,5000,10000),unit='live keys',stage_note='whole solve includes open; export-only unobservable'),Profile('export_pressure','Optional 100000-live-key export scale',(100000,),unit='live keys',metadata={'target_seconds':None,'target_stage_observable':False},stage_note='whole open+export'),Profile('compressed','Compression-enabled puts/gets',(1000,5000,10000),unit='keys'),Profile('batch','Single physical batch record / full reads',(1000,5000,10000),unit='pairs'))
def value(i,revision=0):
    from performance_tests.shared.jsonutil import json_bytes
    result={'i':i,'revision':revision,'flag':bool(i%2),'payload':''}
    result['payload']='x'*(128-len(json_bytes(result)))
    assert len(json_bytes(result))==128
    return result
def key(i):return f'k{i:08d}'
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    # The subject may run inside directory while the checker runs from its parent.
    store = Path(directory).resolve() / 'store'
    options = {'compression': profile_id == 'compressed'}
    compact=profile_id in ('compact','compact_pressure');new=profile_id in ('primary','pressure','compressed','batch')
    operations=[];live={};deleted=set()
    if compact:
        assert size%4==0;m=size//2
        operations=[{'op':'put','key':key(i),'value':value(i)} for i in range(m)]
        operations += [{'op':'put','key':key(i),'value':value(i,1)} for i in range(size//4)]
        operations += [{'op':'delete','key':key(i)} for i in range(size//4,m)]
        live={key(i):value(i,1) for i in range(size//4)};deleted={key(i) for i in range(size//4,m)}
    else:
        live={key(i):value(i) for i in range(size)}
        operations=([{'op':'batch_put','pairs':[{'key':k,'value':v} for k,v in live.items()]}] if profile_id=='batch' else [{'op':'put','key':k,'value':v} for k,v in live.items()])
    md={'call_count':1,'seed':seed,'store':str(store),'options':options,'live':live,'deleted':sorted(deleted),'prepared_records':size,'timed_operations':0,'whole_solve_io':True}
    if new:timed=operations+[{'op':'get','key':k} for k in live];prep=()
    else:
        prep=[{'data_dir':str(store),'options':options,'operations':operations+[{'op':'stats'},{'op':'inspect_storage'},{'op':'export'}]}]
        timed=[{'op':'compact'}] if compact else [{'op':'export'}] if profile_id in ('export','export_pressure') else []
    md['timed_operations']=len(timed);md['prep_calls']=len(prep)
    md['post_records']=None if compact else 1 if profile_id=='batch' else size
    return Fixture(calls=[{'data_dir':str(store),'options':options,'operations':timed}],preparation_calls=prep,metadata=md)

class StoreCheck(Check):
    def __init__(self,pid,size,directory,md):
        self.pid,self.size,self.md=pid,size,md;self.prep=0;self.verified=0;self.deleted=set(md['deleted'])
        super().__init__('P027',1,directory,self.compare)
    def snapshot(self,snap):
        entries=[{'key':k,'value':v} for k,v in sorted(self.md['live'].items())]
        equal(snap['entries'],entries)
        # JSON numeric values may be represented as 1 or 1.0, while the digest
        # describes the exact canonical serialization actually exported.
        equal(snap['checksum'],snapshot_checksum(snap['entries']))
    def compare(self,index,inp,out):
        assert len(out['results'])==len(inp['operations'])
        equal(out['summary']['operations'],len(inp['operations']));equal(out['summary']['live_keys'],len(self.md['live']))
        for operation,result in zip(inp['operations'],out['results']):
            op=operation['op'];equal(result['op'],op)
            if op in ('put','delete'):equal(result['key'],operation['key'])
            elif op=='get':
                k=operation['key'];subset(result,{'op':'get','key':k,'found':k in self.md['live'],'deleted':k in self.deleted})
                equal(result['value'],self.md['live'].get(k))
            elif op=='export':self.snapshot(result['snapshot'])
    def audit(self,inp,out,records):
        self.validate(inp,out);self.compare(0,inp,out)
        stat=next(r['stats'] for r in out['results'] if r['op']=='stats');storage=next(r['storage'] for r in out['results'] if r['op']=='inspect_storage')
        equal(stat['live_keys'],len(self.md['live']))
        if records is not None:equal(stat['total_records'],records)
        equal(stat['tombstones'],self.size//4 if self.pid.startswith('compact') and self.verified==0 and self.prep==0 else 0)
        inspect_layout(storage,Path(self.md['store']),stat)
    def check_preparation(self,index,inp,out):
        assert index==self.prep==0;self.audit(inp,out,self.md['prepared_records']);self.prep+=1
    def verification_calls(self):
        # Reopening in a separate worker also checks compacted deletion identity.
        operations=[{'op':'stats'},{'op':'inspect_storage'},{'op':'export'}]+[{'op':'get','key':k} for k in self.md['deleted']]
        yield {'data_dir':self.md['store'],'options':self.md['options'],'operations':operations}
    def check_verification(self,index,inp,out):
        assert index==self.verified==0
        # compaction removed physical tombstones; preparation had them.
        self.verified=1;self.audit(inp,out,self.md['post_records'])
    def finish(self):super().finish();assert self.prep==self.md['prep_calls'] and self.verified==1,'physical/recovery audit omitted'
def checker(profile_id,size,directory,metadata):return StoreCheck(profile_id,size,directory,metadata)
