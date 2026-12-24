"""Indexed subscriber routing with exact semantic map domains and replay union oracle."""
from collections import Counter
from bisect import bisect_right
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal, contained_report

PROFILES=(
    Profile('sparse','One matching subscriber per event',(50000,100000,200000),default=True,unit='events',metadata={'target_seconds':None,'subscribers':100,'fanout':1,'replays':0}),
    Profile('replay','Late activation and one-thousand-event tail replays',(25000,50000,100000),unit='events',metadata={'target_seconds':None,'subscribers':100,'replays':100,'tail_window':1000}),
    Profile('fanout','Every subscriber matches every event',(2500,5000,10000),unit='events',metadata={'target_seconds':None,'subscribers':100,'fanout':100}),
    Profile('stress','Larger sparse delivery with raw duplicate boundaries',(2000000,),kind='stress',unit='raw events',metadata={'target_seconds':None,'stress':True,'deduplicate':True}),
)
def _input(profile_id,size):
    subscribers=100;subs=[{'id':f's{k:03}','patterns':['*'] if profile_id=='fanout' else [f't{k:03}'],'after_event':size if profile_id=='replay' else 0,**({} if profile_id=='replay' else {'from_offset':0})} for k in range(subscribers)]
    events=[]
    for i in range(size):
        logical=i-1 if profile_id=='stress' and i%10==9 else i
        events.append({'id':f'e{logical:09}','topic':f't{logical%subscribers:03}','type':'entry','payload':{'ordinal':logical,'valid':True}})
    replays=[{'id':s['id'],'from_offset':max(0,size-999)} for s in subs] if profile_id=='replay' else []
    return {'subscriptions':subs,'events':events,'replays':replays,'deduplicate':profile_id=='stress'}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size)
    return Fixture([inp],metadata={'raw_events':size,'subscribers':100,'replays':len(inp['replays']),'fanout':100 if profile_id=='fanout' else 1,'seed':seed})

def reference(inp):
    accepted=[];seen={};duplicates=[]
    for raw,ev in enumerate(inp['events'],1):
        if ev['id'] in seen:duplicates.append({'id':ev['id'],'original_offset':seen[ev['id']]});continue
        offset=len(accepted)+1;seen[ev['id']]=offset;accepted.append((raw,offset,ev))
    bytopic={};raw_positions=[raw for raw,_,_ in accepted]
    for item in accepted:bytopic.setdefault(item[2]['topic'],[]).append(item)
    deliveries={};offsets={};counts=Counter();matched_any=set()
    replays={s['id']:[] for s in inp['subscriptions']}
    for r in inp['replays']:replays[r['id']].append(r['from_offset'])
    for sub in inp['subscriptions']:
        # All frozen patterns are exact single-segment names or the universal '*'.
        candidates=accepted if '*' in sub['patterns'] else [x for topic in sub['patterns'] for x in bytopic.get(topic,[])]
        selected=[];start=sub['from_offset'] if 'from_offset' in sub else bisect_right(raw_positions,sub['after_event'])+1
        for raw,offset,ev in candidates:
            matched_any.add(ev['id']);live=offset>=start
            if live or any(offset>=replay_start for replay_start in replays[sub['id']]):selected.append((offset,ev))
        selected.sort(key=lambda p:p[0]);deliveries[sub['id']]=[ev['id'] for _,ev in selected];offsets[sub['id']]=max((offset for offset,_ in selected),default=0)
        counts.update(ev['topic'] for _,ev in selected)
    return {'deliveries':deliveries,'offsets':offsets,'topic_counts':dict(sorted(counts.items())),'undelivered':[ev['id'] for _,_,ev in accepted if ev['id'] not in matched_any],'duplicates_skipped':duplicates}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        expected=reference(input_data)
        for name in ('deliveries','offsets','topic_counts','undelivered'):equal(result.get(name),expected[name],name+' semantic domain/value differs')
        contained_report(result.get('duplicates_skipped'),expected['duplicates_skipped'])
def checker(profile_id,size,directory,metadata):return Checker()
