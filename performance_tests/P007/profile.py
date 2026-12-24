"""Content-addressed archive workloads with mandatory independent full semantic rereads.

The format is subject-defined. This checker proves content/id round trips and byte
statistics, not the physical chunk-offset layout. That requires a frozen trusted
format decoder; total process memory likewise does not prove transient-content RSS.
"""
import base64, hashlib
from datetime import datetime, timedelta, timezone
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal, close

PROFILES=(
    Profile('ingest','512-byte logs, ten logical ids per content',(12500,25000,50000),default=True,unit='records',metadata={'target_seconds':None,'transient_content_limit_bytes':100000000,'memory_claim':'requires component attribution; process peak alone is diagnostic','physical_format_claim':'requires trusted decoder','bytes_per_content':512}),
    Profile('query','Verified prior archive, sparse lookup and tail range',(12500,25000,50000),unit='records',metadata={'target_seconds':None,'whole_archive_validation_in_timer':True}),
    Profile('merge','Two independent archives with overlapping content identities',(12500,25000,50000),unit='records',metadata={'target_seconds':None}),
    Profile('stress','Larger input and content archive',(2000000,),kind='stress',unit='records',metadata={'target_seconds':None,'stress':True}),
)
BASE=datetime(2024,1,1,tzinfo=timezone.utc)
def _content(uid,seed):
    head=f'{seed}:{uid:08}:中文|';count=512-len(head.encode());fill=hashlib.sha256(f'{seed}:{uid}'.encode()).hexdigest()
    return head+(fill*((count+63)//64))[:count]
def _timestamp(i):return (BASE+timedelta(microseconds=i)).isoformat(timespec='microseconds').replace('+00:00','Z')
def _records(size,seed,start=0,end=None):
    unique=max(1,size//10)
    return [{'id':f'r{i:09}','timestamp':_timestamp(i),'content':_content(i%unique,seed)} for i in range(start,size if end is None else end)]
def _keys(size,seed):return [hashlib.sha256(_content(i,seed).encode()).hexdigest() for i in range(max(1,size//10))]
def _queries(size,seed,all_contents=False):
    keys=_keys(size,seed)
    return {'lookup':keys if all_contents else keys[:min(1000,len(keys))]+['0'*64], 'range':{'start':_timestamp(0 if all_contents else max(0,size-10000)),'end':_timestamp(size-1)}}
CONFIG={'compression':'zlib','compression_level':3,'target_chunk_bytes':65536,'timezone':'UTC'}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES} and size>0)
    metadata={'profile_id':profile_id,'size':size,'seed':seed,'bytes_per_content':512,'prepared_archives':[]}
    prep=[]
    if profile_id=='query':prep=[{'records':_records(size,seed),'config':CONFIG}]
    elif profile_id=='merge':
        split=max(1,size//2);prep=[{'records':_records(size,seed,0,split),'config':CONFIG},{'records':_records(size,seed,split,size),'config':CONFIG}]
    def calls():
        inp={'records':[] if prep else _records(size,seed),'queries':_queries(size,seed),'config':CONFIG}
        if profile_id=='query':inp['archive']=metadata['prepared_archives'][0]
        elif profile_id=='merge':inp['archives']=metadata['prepared_archives']
        yield inp
    return Fixture(calls(),preparation_calls=prep,metadata=metadata)

class Checker(BaseChecker):
    def __init__(self,profile_id,size,metadata):self.profile_id=profile_id;self.size=size;self.seed=metadata['seed'];self.metadata=metadata;self.final_archive=None;self.verified=False
    def _check(self,inp,result,records,mode):
        require(type(result) is dict);equal(result.get('verified'),True)
        archive=result.get('archive');require(type(archive) is str)
        try:raw=base64.b64decode(archive,validate=True)
        except Exception as error:raise AssertionError('archive is not strict base64') from error
        require(bool(raw),'nonempty source must have an archive')
        byid={};contents={};keys=[]
        for rec in records:
            if rec['id'] in byid:equal(byid[rec['id']],rec);continue
            byid[rec['id']]=rec;key=hashlib.sha256(rec['content'].encode()).hexdigest()
            if key not in contents:keys.append(key);contents[key]=rec['content']
        stats=result.get('stats');require(type(stats) is dict)
        byte_count=sum(len(rec['content'].encode()) for rec in byid.values())
        for k,v in {'seen':len(byid),'unique':len(contents),'duplicates':len(byid)-len(contents),'uncompressed_bytes':byte_count,'compressed_bytes':len(raw),'mode':mode}.items():equal(stats.get(k),v,k+' differs')
        close(stats.get('ratio'),len(raw)/byte_count if byte_count else 0,abs_tol=1e-9,rel_tol=1e-12)
        require(type(stats.get('chunks')) is int and stats['chunks']>0)
        index=result.get('index');require(type(index) is dict and type(index.get('keys')) is list)
        entries=index['keys'];equal([entry.get('key') for entry in entries],keys,'content index identity/order differs')
        locations=[]
        for entry in entries:
            require(type(entry.get('chunk')) is int and 0<=entry['chunk']<stats['chunks']);require(type(entry.get('offset')) is int and entry['offset']>=0)
            locations.append((entry['chunk'],entry['offset']))
        require(len(set(locations))==len(locations),'distinct contents share an impossible start location')
        queries=inp.get('queries',{});lookups=result.get('lookup');wanted=queries.get('lookup',[])
        require(type(lookups) is list and len(lookups)==len(wanted))
        for actual,key in zip(lookups,wanted):equal(actual.get('key'),key);equal(actual.get('content'),contents.get(key),'lookup reconstructed wrong content')
        ids=[]
        if 'range' in queries:
            # These frozen fixtures use normalized UTC times; input order is chronology.
            limits=queries['range'];ids=[r['id'] for r in byid.values() if limits['start']<=r['timestamp']<=limits['end']]
        equal(result.get('range'),ids,'range lost logical duplicate-content ids')
        return archive
    def check_preparation(self,index,input_data,result):
        archive=self._check(input_data,result,input_data['records'],'ingest')
        self.metadata['prepared_archives'].append(archive)
    def check(self,index,input_data,result):
        records=_records(self.size,self.seed)
        self.final_archive=self._check(input_data,result,records,'merge' if self.profile_id in ('query','merge') else 'ingest')
    def verification_calls(self):
        require(self.final_archive is not None,'timed solve missing')
        return [{'archive':self.final_archive,'records':[],'queries':_queries(self.size,self.seed,True),'config':CONFIG}]
    def check_verification(self,index,input_data,result):
        self._check(input_data,result,_records(self.size,self.seed),'merge');self.verified=True
    def finish(self):require(self.verified,'full archive reconstruction verification missing')

def checker(profile_id,size,directory,metadata):return Checker(profile_id,size,metadata)
