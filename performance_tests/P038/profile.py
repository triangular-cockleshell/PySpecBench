"""Deterministic actor profiles and separately labelled trusted encoding cost."""
from copy import deepcopy
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

SIZES=(25000,50000,100000)
PROFILES=[Profile('messages','Thousand actors, one message each actor/tick',SIZES,default=True,unit='messages'),
          Profile('sparse_ticks','Fifty actors over sparse ticks',SIZES,unit='ticks'),
          Profile('replies','Requests and correlated generated replies',SIZES),
          Profile('resume','Actual actor snapshot continuation',SIZES),
          Profile('serialization','Uniform trusted report encoding',SIZES,kind='serialization',
                  stage_note='trusted canonical JSON/UTF-8 encoding of returned report, separately from solve',
                  metadata={'original_target_seconds':5,'not_subject_serializer_implementation':True})]


def base_source(profile_id,size):
    sparse=profile_id=='sparse_ticks';replies=profile_id=='replies';count=max(1,size//2) if replies else (size+99)//100 if sparse else size
    actors=50 if sparse else min(1000,max(1,count))
    declarations=[]
    for i in range(actors):
        ops=[{'op':'increment','field':'n','amount':1}]
        if replies:ops.append({'op':'reply','to':f'a{(i+1)%actors:04d}','type':'ack','payload':{'ok':True}})
        handlers=[{'on':'go','ops':ops}]
        if replies:handlers.append({'on':'ack','ops':[{'op':'increment','field':'n','amount':1}]})
        declarations.append({'id':f'a{i:04d}','initial_state':{'n':0},'capacity':1,'max_restarts':0,'handlers':handlers})
    messages=[{'id':f'm{i:09d}','tick':100*i if sparse else (i//actors)*(2 if replies else 1),'to':f'a{i%actors:04d}','type':'go','payload':{'v':i%10},'delay_ticks':0} for i in range(count)]
    ticks=size if sparse else ((count+actors-1)//actors)*(2 if replies else 1)
    return {'actors':declarations,'messages':messages,'ticks':ticks}


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES});source=base_source(profile_id,size)
    metadata={'profile_id':profile_id,'size':size,'actors':len(source['actors']),'external_messages':len(source['messages']),'total_ticks':source['ticks']}
    if profile_id!='resume':return Fixture([source],metadata=metadata)
    split=max(1,source['ticks']//2);metadata['split_tick']=split
    def calls():
        require('_prepared_snapshot' in metadata,'A real preparation snapshot is required')
        yield {'snapshot':deepcopy(metadata['_prepared_snapshot']),'ticks':source['ticks']-split,'messages':[]}
    return Fixture(calls(),preparation_calls=[dict(source,ticks=split)],metadata=metadata)


def expected_events(metadata,cutoff):
    mode=metadata['profile_id'];actors=metadata['actors'];count=metadata['external_messages'];events=[];generated=0
    for i in range(count):
        tick=100*i if mode=='sparse_ticks' else (i//actors)*(2 if mode=='replies' else 1)
        if tick<cutoff:
            events.append({'tick':tick,'actor':f'a{i%actors:04d}','message_id':f'm{i:09d}'})
            if mode=='replies':
                generated+=1
                if tick+1<cutoff:events.append({'tick':tick+1,'actor':f'a{(i+1)%actors:04d}','message_id':f'generated:{i}'})
    # External deliveries and reply deliveries occupy separate ticks here.
    events.sort(key=lambda e:(e['tick'],int(e['message_id'].split(':')[1]) if ':' in e['message_id'] else int(e['message_id'][1:])))
    return events,generated


class Checker(Checked):
    def compare(self,source,result):
        end=source.get('snapshot',{}).get('next_tick',0)+source['ticks'];m=self.metadata;events,generated=expected_events(m,end)
        contained_report(result['processed'],events);equal(result['rejected'],[]);equal(result['dead_letters'],[])
        counts={f'a{i:04d}':0 for i in range(m['actors'])}
        for event in events:counts[event['actor']]+=1
        equal([a['id'] for a in result['actors']],sorted(counts))
        for actor in result['actors']:
            contained_report(actor,{'processed':counts[actor['id']],'terminated':False,'restarts':0});equal(actor['state'],{'n':counts[actor['id']]})
        total=m['external_messages']+generated
        contained_report(result['summary'],{'messages':total,'processed':len(events),'rejected':0,'dead':0,'unhandled':0,'pending':total-len(events),'terminated_actors':0})
        snap=result['snapshot'];equal(snap['next_tick'],end);equal(snap['next_arrival_sequence'],len(events));equal(snap['next_generated_sequence'],generated)
        equal(set(snap['seen_message_ids']),{f'm{i:09d}' for i in range(m['external_messages'])}|{f'generated:{i}' for i in range(generated)})
        equal(len(snap['seen_message_ids']),total);equal({a['id'] for a in snap['actors']},set(counts))
        for actor in snap['actors']:
            equal(actor['state'],{'n':counts[actor['id']]});contained_report(actor,{'processed':counts[actor['id']],'capacity':1,'max_restarts':0,'terminated':False,'restarts':0})
            equal(actor['initial_state'],{'n':0});equal(actor['mailbox'],[])
            ops=[{'op':'increment','field':'n','amount':1}]
            if m['profile_id']=='replies':ops.append({'op':'reply','to':f'a{(int(actor["id"][1:])+1)%m["actors"]:04d}','type':'ack','payload':{'ok':True}})
            handlers=[{'on':'go','ops':ops}]
            if m['profile_id']=='replies':handlers.append({'on':'ack','ops':[{'op':'increment','field':'n','amount':1}]})
            equal(actor['handlers'],handlers,'Snapshot lost or changed declared handler behavior')
        contained_report(snap['logs'],{'processed':events,'rejected':[],'dead_letters':[]})
        if total==len(events):equal(snap['scheduled_messages'],[])
    def check_preparation(self,index,source,result):
        self.prepare_accept(index,source,result);self.compare(source,result);self.metadata['_prepared_snapshot']=deepcopy(result['snapshot'])
    def check(self,index,source,result):
        self.accept(index,source,result);self.compare(source,result);self.metadata['_done_snapshot']=deepcopy(result['snapshot'])
    def verification_calls(self):return [{'snapshot':deepcopy(self.metadata['_done_snapshot']),'ticks':0,'messages':[]}]
    def check_verification(self,index,source,result):
        from functional_tests.P038.contracts import validate_output
        equal(index,self.verified);validate_output(result,source,self.directory);self.verified+=1;self.compare(source,result)
    def finish(self):
        super().finish();equal(self.prepared,1 if self.metadata['profile_id']=='resume' else 0);equal(self.verified,1)


def checker(profile_id,size,directory,metadata):return Checker('P038',directory,metadata)
