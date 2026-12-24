"""Fully specified four-stage workloads; returned caches remain working memory."""
from copy import deepcopy
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive
from functional_tests.P036.contracts import COUNTERS

SIZES=(20000,40000,80000)
PROFILES=[Profile('four_stage','Map/filter/dedup/aggregate',SIZES,default=True,unit='records'),
          Profile('resume','Real bounded checkpoint continuation',SIZES),
          Profile('working_memory','Four-stage total-process memory',SIZES,kind='memory',metadata={'memory_scope':'total process observation; cached working objects are not subtracted'}),
          Profile('million_records','Optional million-record scale',(1000000,),kind='stress',metadata={'workload_class':'stress','target_seconds':None}),
          Profile('million_memory','Optional million-record memory workload',(1000000,),kind='stress',
                  metadata={'workload_class':'stress','requested_metric':'memory','original_auxiliary_budget_bytes':256*1048576,'exact_auxiliary_budget_evidence':'unknown'})]


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES});k=max(1,size//20);groups=min(1000,k)
    records=[{'id':i,'key':i%k,'group':i%groups,'value':i%100,'phase':(i//k)%10,'text':f'tag-{i%128:03d}'} for i in range(size)]
    config={'chunk_size':min(1000,max(1,size//4)) if profile_id=='resume' else 1000,'failure_policy':'skip',
            'retry':{'max_attempts':1,'base_delay':0,'seed':seed},'stages':[
                {'name':'map','type':'map','rules':[{'field':'value','op':'add','amount':1},{'field':'value','op':'multiply','amount':2}]},
                {'name':'filter','type':'filter','rule':{'field':'phase','op':'<','value':8}},
                {'name':'dedup','type':'dedup','key_field':'key','content_digest':False},
                {'name':'aggregate','type':'aggregate','group_by':['group'],'aggregations':[{'func':'sum','field':'value'},{'func':'count'},{'func':'min','field':'value'},{'func':'max','field':'value'},{'func':'avg','field':'value'}]}]}
    source={'records':records,'config':config,'transient_failures':[],'max_chunks':None};metadata={'profile_id':profile_id,'size':size,'unique_keys':k,'groups':groups}
    if profile_id!='resume':return Fixture([source],metadata=metadata)
    prep=dict(source,max_chunks=1)
    def calls():
        require('_prepared_checkpoint' in metadata,'Validated bounded checkpoint is required')
        yield dict(source,config=dict(config,checkpoint=metadata['_prepared_checkpoint']))
    return Fixture(calls(),preparation_calls=[prep],metadata=metadata)


def expected(source,limit=None,publish=True):
    records=source['records'] if limit is None else source['records'][:limit]
    retained=0;winners={}
    for record in records:
        if record['phase']<8:
            retained+=1
            if record['key'] not in winners:winners[record['key']]=dict(record,value=(record['value']+1)*2)
    groups={}
    for row in winners.values():groups.setdefault(row['group'],[]).append(row['value'])
    aggregates={str(group):{'sum_value':sum(values),'count':len(values),'min_value':min(values),'max_value':max(values),'avg_value':sum(values)/len(values)} for group,values in groups.items()} if publish else {}
    output=[dict(group=int(key),**aggregates[key]) for key in sorted(aggregates)]
    counters=lambda **kw:dict(dict.fromkeys(COUNTERS,0),**kw)
    n=len(records);unique=len(winners)
    stages={'map':counters(processed=n,succeeded=n,attempts=n),
            'filter':counters(processed=n,succeeded=retained,dropped=n-retained,attempts=n),
            'dedup':counters(processed=retained,succeeded=unique,deduped=retained-unique,attempts=retained),
            'aggregate':counters(processed=unique,succeeded=unique,attempts=unique,aggregates_computed=len(aggregates))}
    return output,aggregates,{'per_stage':stages,'totals':{c:sum(s[c] for s in stages.values()) for c in COUNTERS}}


class Checker(Checked):
    def compare_full(self,source,result):
        output,aggregates,metrics=expected(source);equal(result['output_records'],output);equal(result['aggregates'],aggregates)
        contained_report(result['metrics'],metrics);equal(result['quarantined'],[])
        chunks=(len(source['records'])+source['config']['chunk_size']-1)//source['config']['chunk_size']
        contained_report(result['progress'],{'completed_chunks':chunks,'total_chunks':chunks,'all_records_attempted':True,'quarantined_records':0,'complete':True})
    def check_preparation(self,index,source,result):
        self.prepare_accept(index,source,result);n=len(source['records']);limit=min(n,source['config']['chunk_size']);complete=limit==n
        if complete:self.compare_full(source,result)
        else:
            output,aggregates,metrics=expected(source,limit,False)
            equal(result['output_records'],output);equal(result['aggregates'],aggregates);equal(result['quarantined'],[])
            contained_report(result['metrics'],metrics)
            contained_report(result['progress'],{'completed_chunks':1,'total_chunks':(n+source['config']['chunk_size']-1)//source['config']['chunk_size'],
                                                'all_records_attempted':False,'quarantined_records':0,'complete':False})
        self.metadata['_prepared_checkpoint']=result['checkpoint']
    def check(self,index,source,result):
        self.accept(index,source,result);self.compare_full(source,result);self.metadata['_done_checkpoint']=result['checkpoint'];self.metadata['_source']=source
    def verification_calls(self):
        source=self.metadata['_source'];return [dict(source,config=dict(source['config'],checkpoint=self.metadata['_done_checkpoint']),max_chunks=None)]
    def check_verification(self,index,source,result):
        from functional_tests.P036.contracts import validate_output
        equal(index,self.verified);validate_output(result,source,self.directory);self.verified+=1;self.compare_full(source,result)
    def finish(self):
        super().finish();equal(self.prepared,1 if self.metadata['profile_id']=='resume' else 0);equal(self.verified,1)


def checker(profile_id,size,directory,metadata):return Checker('P036',directory,metadata)
