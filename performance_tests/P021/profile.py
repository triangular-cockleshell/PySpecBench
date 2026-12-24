"""Whole-solve search measurements; opaque snapshots are semantically restored."""
import math
from decimal import Decimal
from fractions import Fraction
from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset,equal
PROFILES=(Profile('primary','Whole index including returned snapshot',(500,1000,2000),default=True,unit='documents',stage_note='whole solve(index): index and returned snapshot construction'),Profile('pressure','Optional 100M-token index scale',(100000,),unit='documents',timeout_seconds=600,metadata={'target_seconds':None,'tokens_per_document':1000,'target_stage_not_separable':True}),Profile('load','Whole snapshot load and return',(500,1000,2000),unit='documents',stage_note='whole solve(load_snapshot), includes returned snapshot construction'),Profile('load_pressure','Optional 100000-document load',(100000,),unit='documents',timeout_seconds=600,metadata={'target_seconds':None}),Profile('queries','Whole snapshot load plus selective query bank',(500,1000,2000),unit='documents',timeout_seconds=900,stage_note='each solve includes snapshot loading; loaded-query-only is unobservable'),Profile('query_pressure','Optional index selective-query scale',(100000,),unit='documents',timeout_seconds=1800,metadata={'target_seconds':None,'loaded_query_target_observable':False},stage_note='whole snapshot load+query; no 100ms loaded-query verdict'),Profile('broad','Whole snapshot load plus broad ranking',(500,1000,2000),unit='documents',timeout_seconds=900))
def geometry(size):return max(1,size//100)
def corpus(size):
    width=geometry(size);bodies={}
    docs=[]
    for i in range(size):
        g=i//width;key=(g,i%2)
        if key not in bodies:bodies[key]=' '.join(['common']*800+[f'g{g:03d}']*100+['target' if i%2==0 else 'other']*99)
        docs.append({'id':f'd{i:08d}','title':f'd{i:08d}','body':bodies[key],'tags':[]})
    return docs

def statistics(size):
    width=geometry(size);df={f'd{i:08d}':1 for i in range(size)}
    for start in range(0,size,width):df[f'g{start//width:03d}']=min(width,size-start)
    df['common']=size;df['target']=(size+1)//2
    if size//2:df['other']=size//2
    return {'document_count':size,'unique_terms':len(df),'total_postings':4*size,'document_frequency':dict(sorted(df.items()))}
def queries(size,broad=False):
    if broad:return [{'text':'common:body','limit':10},{'text':'target:body','limit':10},{'text':'-other','limit':10}]
    groups=(size+geometry(size)-1)//geometry(size);chosen=sorted({0,groups//3,2*groups//3,groups-1})
    result=[]
    for g in chosen:
        result += [{'text':f'g{g:03d}:body','limit':10},{'text':f'g{g:03d} target','limit':10},{'text':f'"g{g:03d} target":body','limit':10}]
    for i in sorted({0,size//2,size-1}):result.append({'text':f'd{i:08d}:title','limit':10})
    result.append({'text':'absent','limit':10});result.append({'text':'common:body','limit':10})
    return result

def search_expected(size,query):
    text=query['text'];width=geometry(size);stats=statistics(size);pairs=[]
    if text.startswith('d') and text.endswith(':title'):
        n=int(text[1:-6]);ids=[n] if n<size else [];pairs=[(text[:-6],3)]
    elif text=='absent':ids=[]
    elif text=='common:body':ids=list(range(size));pairs=[('common',800)]
    elif text=='target:body':ids=list(range(0,size,2));pairs=[('target',99)]
    elif text=='-other':ids=list(range(0,size,2))
    else:
        g=int(text.split('g',1)[1][:3]);ids=list(range(g*width,min(size,(g+1)*width)));pairs=[(f'g{g:03d}',100)]
        if 'target' in text:ids=[i for i in ids if i%2==0];pairs.append(('target',99))
    score=Fraction(0)
    for term,tf in pairs:
        if ids:score+=tf*Fraction(Decimal(str(1.0+math.log((size+1)/(stats['document_frequency'][term]+1)))))
    returned=float(round(score,6));offset=query.get('offset',0);selected=ids[offset:offset+query.get('limit',10)]
    return {'matches':[{'id':f'd{i:08d}','score':returned} for i in selected],'total':len(ids),'statistics':stats,'snapshot':None,'message':''}

def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    assert size>=2
    md={'call_count':1,'documents':size,'tokens':1000*size,'seed':seed,'snapshot_shape':'implementation-defined','loaded_query_only_observable':False}
    is_index=profile_id in ('primary','pressure')
    bank=queries(size,profile_id=='broad');md['query_bank']=bank
    if profile_id in ('queries','query_pressure','broad'):md['call_count']=len(bank)
    def calls():
        if is_index:yield {'operation':'index','documents':corpus(size)}
        elif profile_id in ('load','load_pressure'):yield {'operation':'load_snapshot','snapshot':md['prepared_snapshot']}
        else:
            for q in bank:yield {'operation':'search','snapshot':md['prepared_snapshot'],'query':q}
    prep=() if is_index else [{'operation':'index','documents':corpus(size)}]
    return Fixture(calls=calls(),preparation_calls=prep,metadata=md)

class IndexCheck(Check):
    def __init__(self,pid,size,directory,md):
        self.pid,self.size,self.md=pid,size,md;self.prep=0;self.verified=0
        super().__init__('P021',md['call_count'],directory,self.compare)
    def nonsearch(self,inp,out):
        subset(out,{'matches':[],'total':0,'statistics':statistics(self.size),'message':''});equal(out['statistics']['document_frequency'],statistics(self.size)['document_frequency'])
        assert list(out['statistics']['document_frequency'])==sorted(out['statistics']['document_frequency'])
        assert out['snapshot'] is not None,'index/load must deliver a restorable snapshot'
    def compare(self,i,inp,out):
        if inp['operation']=='search':
            want=search_expected(self.size,inp['query']);subset(out,want);equal(out['statistics']['document_frequency'],want['statistics']['document_frequency'])
            assert list(out['statistics']['document_frequency'])==sorted(out['statistics']['document_frequency'])
        else:self.nonsearch(inp,out);self.md['verification_snapshot']=out['snapshot']
    def check_preparation(self,index,inp,out):
        assert index==self.prep==0;self.validate(inp,out);self.nonsearch(inp,out);self.md['prepared_snapshot']=out['snapshot'];self.prep+=1
    def verification_calls(self):
        # A separate verification process prevents a fake global corpus from rescuing a fake snapshot.
        snapshot=self.md.get('verification_snapshot',self.md.get('prepared_snapshot'))
        assert snapshot is not None
        for q in self.md['query_bank']:yield {'operation':'search','snapshot':snapshot,'query':q}
    def check_verification(self,index,inp,out):
        assert index==self.verified;self.validate(inp,out);self.compare(index,inp,out);self.verified+=1
    def finish(self):
        super().finish();assert self.verified==len(self.md['query_bank']),'snapshot semantics were not completely checked'
        if self.pid not in ('primary','pressure'):assert self.prep==1

def checker(profile_id,size,directory,metadata):return IndexCheck(profile_id,size,directory,metadata)
