"""Whole event/attribute reconstruction and ordered causal/gap/orphan diagnostics."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal,ROUND_HALF_UP
from collections import defaultdict
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal, contained_report

PROFILES=(
    Profile('mixed','Complete/orphan/out-of-order traces with occasional long gaps',(50000,100000,200000),default=True,unit='logs',metadata={'target_seconds':5,'events_per_trace':200,'trace_mix':'80% complete, 10% orphan, 10% input inversion'}),
    Profile('long_trace','Long traces with parent and temporal anomalies',(25000,50000,100000),unit='logs',metadata={'target_seconds':None,'trace_count':10}),
    Profile('stress','Larger trace correlation report',(400000,),kind='stress',unit='logs',metadata={'target_seconds':None,'stress':True}),
)
BASE=datetime(2024,1,1,tzinfo=timezone.utc)
def _input(profile_id,size,seed):
    traces=min(size,10 if profile_id=='long_trace' else max(1,size//200));logs=[]
    for i in range(size):
        trace=i%traces;ordinal=i//traces;category=trace%10
        t=BASE+timedelta(milliseconds=ordinal*100+(70000 if category==0 and ordinal>=100 else 0))
        if category==9 and ordinal in (1,2):t=BASE+timedelta(milliseconds=(3-ordinal)*100)
        parent=None if ordinal==0 else f'l{trace:05}_{ordinal-1:07}'
        if category==8 and ordinal==1:parent=f'missing_{trace:05}'
        logs.append({'log_id':f'l{trace:05}_{ordinal:07}','trace_id':f't{trace:05}','parent_id':parent,'timestamp':t.isoformat() if i%2==0 else t.astimezone(timezone(timedelta(hours=8))).isoformat(),'event':'entry','severity':['INFO','WARNING','DEBUG'][ordinal%3],'service':f's{ordinal%5}','attributes':{'ordinal':ordinal,'seed':seed,'中文':[True,None,ordinal%7]}})
    return {'logs':logs,'options':{'max_gap_seconds':60}}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});return Fixture([_input(profile_id,size,seed)],metadata={'logs':size,'seed':seed})

def _time(text):return datetime.fromisoformat(text.replace('Z','+00:00')).astimezone(timezone.utc)
def _stamp(time):return time.isoformat(timespec='microseconds').replace('+00:00','Z')
def reference(inp):
    groups=defaultdict(list)
    for row in inp['logs']:groups[row['trace_id']].append((_time(row['timestamp']),row))
    result=[];orphans=[];counts=defaultdict(int)
    for trace in sorted(groups):
        original=groups[trace];known={r['log_id']:t for t,r in original};ordered=sorted(original,key=lambda p:(p[0],p[1]['log_id']))
        orphan_rows=[r for _,r in original if r['parent_id'] is not None and r['parent_id'] not in known];orphan_rows.sort(key=lambda r:r['log_id']);orphans.extend({'log_id':r['log_id'],'parent_id':r['parent_id']} for r in orphan_rows)
        descent=any(a[0]>b[0] for a,b in zip(original,original[1:]));causal=any(r['parent_id'] in known and known[r['parent_id']]>t for t,r in original)
        status='out_of_order' if descent or causal else ('incomplete' if orphan_rows or sum(r['parent_id'] is None for _,r in original)!=1 else 'complete');counts[status]+=1
        warning_pairs=[]
        for (ta,ra),(tb,rb) in zip(ordered,ordered[1:]):
            if (tb-ta).total_seconds()>inp['options']['max_gap_seconds']:warning_pairs.append(('gap',ra['log_id'],rb['log_id']))
        warning_pairs.extend(('orphan',r['log_id'],r['parent_id']) for r in orphan_rows)
        events=[]
        for time,row in ordered:events.append({**{key:row[key] for key in ('log_id','trace_id','parent_id','event','severity','service','attributes')},'timestamp':_stamp(time)})
        delta=ordered[-1][0]-ordered[0][0];microseconds=delta.days*86400000000+delta.seconds*1000000+delta.microseconds
        result.append({'trace_id':trace,'status':status,'start_time':_stamp(ordered[0][0]),'end_time':_stamp(ordered[-1][0]),'duration_ms':float((Decimal(microseconds)/1000).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)),'event_count':len(events),'events':events,'warnings':[f'{kind}: {a} -> {b}' for kind,a,b in warning_pairs]})
    orphans.sort(key=lambda r:(r['log_id'],r['parent_id']))
    return {'traces':result,'orphans':orphans,'stats':{'total_logs':len(inp['logs']),'total_traces':len(result),'complete':counts['complete'],'incomplete':counts['incomplete'],'out_of_order':counts['out_of_order'],'max_trace_events':max((len(t['events']) for t in result),default=0),'orphan_count':len(orphans),'warning_count':sum(len(t['warnings']) for t in result)}}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        expected=reference(input_data);contained_report(result.get('stats'),expected['stats']);contained_report(result.get('orphans'),expected['orphans'])
        actual=result.get('traces');require(type(actual) is list and len(actual)==len(expected['traces']))
        for got,want in zip(actual,expected['traces']):
            contained_report(got,{k:v for k,v in want.items() if k not in ('events','warnings')},numeric_tolerance=1e-9)
            contained_report(got.get('events'),want['events'])
            for ge,we in zip(got['events'],want['events']):equal(ge['attributes'],we['attributes'],'attributes were modified or filtered')
            warnings=got.get('warnings');require(type(warnings) is list and len(warnings)==len(want['warnings']))
            for message,pair in zip(warnings,want['warnings']):
                _,ids=pair.split(': ',1);a,b=ids.split(' -> ')
                require(type(message) is str and a in message and b in message and bool(message.strip()),'warning must identify the prescribed adjacent/orphan pair in order')

def checker(profile_id,size,directory,metadata):return Checker()
