"""Independent semantic checks for version 2.0; no generated code is imported."""
import math
from fractions import Fraction

def equivalent(actual, expected, tolerance=1e-9):
    if isinstance(expected,dict):
        assert isinstance(actual,dict) and set(expected)<=set(actual)
        for k,v in expected.items(): equivalent(actual[k],v,tolerance)
    elif isinstance(expected,list):
        assert isinstance(actual,list) and len(actual)==len(expected)
        for a,b in zip(actual,expected): equivalent(a,b,tolerance)
    elif type(expected) in (int,float):
        assert type(actual) in (int,float) and (type(actual) is int or math.isfinite(actual))
        assert type(expected) is int or math.isfinite(expected)
        assert abs(Fraction(actual)-Fraction(expected))<=Fraction(tolerance), (actual,expected)
    else: assert type(actual) is type(expected) and actual==expected, (actual,expected)

import datetime
import re
import json
from decimal import Decimal,ROUND_HALF_UP
from functional_tests.shared.jsonutil import json_equal

def event_attributes(actual, expected):
    assert len(actual)==len(expected)
    for got,want in zip(actual,expected):
        assert json_equal(got['attributes'],want['attributes']), 'Event attributes must be passed through unchanged'

def instant(s):
    d=datetime.datetime.fromisoformat(s.replace('Z','+00:00'))
    return d.replace(tzinfo=datetime.timezone.utc) if d.tzinfo is None else d.astimezone(datetime.timezone.utc)

def correlation_reference(inp):
    groups={}
    for i,e in enumerate(inp['logs']):groups.setdefault(e['trace_id'],[]).append((i,e,instant(e['timestamp'])))
    traces=[];orphans=[];stats={k:0 for k in ('total_logs','total_traces','complete','incomplete','out_of_order','max_trace_events','orphan_count','warning_count')}
    for tid,original in sorted(groups.items()):
        known={e['log_id']:(e,t) for _,e,t in original};ordered=sorted(original,key=lambda x:(x[2],x[0]))
        orphan=[e for _,e,_ in original if e.get('parent_id') is not None and e['parent_id'] not in known]
        bad=any(a[2]>b[2] for a,b in zip(original,original[1:])) or any(e.get('parent_id') in known and known[e['parent_id']][1]>t for _,e,t in original)
        status='out_of_order' if bad else 'incomplete' if orphan or sum(e.get('parent_id') is None for _,e,_ in original)!=1 else 'complete'
        events=[{**{k:e[k] for k in ('log_id','trace_id','event','severity','service')},'parent_id':e.get('parent_id'),'attributes':e.get('attributes',{}),'timestamp':t.strftime('%Y-%m-%dT%H:%M:%S.%fZ')} for _,e,t in ordered]
        gap_pairs=[(a[1]['log_id'],b[1]['log_id']) for a,b in zip(ordered,ordered[1:]) if (b[2]-a[2]).total_seconds()>inp.get('options',{}).get('max_gap_seconds',60)]
        orphan=sorted(orphan,key=lambda e:e['log_id'])
        warning_ids=gap_pairs+[(e['log_id'],e['parent_id']) for e in orphan]
        delta=ordered[-1][2]-ordered[0][2]; micros=(delta.days*86400+delta.seconds)*1000000+delta.microseconds
        duration=float((Decimal(micros)/1000).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
        traces.append({'trace_id':tid,'status':status,'start_time':events[0]['timestamp'],'end_time':events[-1]['timestamp'],'duration_ms':duration,'event_count':len(events),'events':events,'warning_ids':warning_ids})
        orphans.extend({'log_id':e['log_id'],'parent_id':e['parent_id']} for e in orphan);stats[status]+=1
    stats.update(total_logs=len(inp['logs']),total_traces=len(traces),max_trace_events=max((t['event_count'] for t in traces),default=0),orphan_count=len(orphans),warning_count=sum(len(t['warning_ids']) for t in traces))
    return traces,sorted(orphans,key=lambda o:(o['log_id'],o['parent_id'])),stats

def _complete_correlation(actual,input_data,workdir,args):
    traces,orphans,stats=correlation_reference(input_data)
    assert len(actual['traces'])==len(traces)
    for got,want in zip(actual['traces'],traces):
        ids=want.pop('warning_ids');equivalent(got,want,0)
        event_attributes(got['events'],want['events'])
        assert len(got['warnings'])==len(ids)
        for text,pair in zip(got['warnings'],ids): assert all(names_id(text,i) for i in pair) and text.strip()
    equivalent(actual['orphans'],orphans,0);equivalent(actual['stats'],stats,0)


def names_id(message, identity):
    # Whole identifiers, including JSON-escaped forms; g1 inside g10 is not g1.
    variants={identity,json.dumps(identity,ensure_ascii=True)[1:-1]}
    return any(re.search(r'(?<![\w.-])'+re.escape(value)+r'(?![\w-]|\.[\w-])',message) for value in variants)


def _trace_pairs(actual, expected):
    from functional_tests.shared.records import RequirementNotObserved
    indexed={}
    for trace in actual:
        indexed.setdefault(trace['trace_id'],[]).append(trace)
    missing=False
    for want in expected:
        found=indexed.get(want['trace_id'],[])
        if len(found)==1:yield found[0],want
        else:missing=True
    if missing:
        raise RequirementNotObserved('A required trace is missing or duplicated; its dependent fields cannot all be observed')


def correlation(actual,input_data,workdir,args):
    from functional_tests.shared.records import RequirementNotObserved
    fr=args.get('fr')
    if not fr:return _complete_correlation(actual,input_data,workdir,args)
    traces,orphans,stats=correlation_reference(input_data)
    if fr=='FR-01':
        # Successful acceptance of arbitrary attributes must produce observable events.
        observed={e['log_id'] for t in actual['traces'] for e in t['events']}
        if observed!={e['log_id'] for e in input_data['logs']}:
            raise RequirementNotObserved('Accepted valid logs did not yield all event observations')
    if fr=='FR-02':
        project=lambda ts:sorted((t['trace_id'],sorted(e['log_id'] for e in t['events'])) for t in ts)
        assert project(actual['traces'])==project(traces)
    fields={'FR-04':('start_time','end_time','duration_ms'),'FR-05':('status',)}
    if fr in fields:
        for got,want in _trace_pairs(actual['traces'],traces):
            equivalent({k:got[k] for k in fields[fr]},{k:want[k] for k in fields[fr]},0)
    if fr=='FR-03':
        for got,want in _trace_pairs(actual['traces'],traces):
            # Event membership belongs to grouping; present events still expose field errors.
            wants={e['log_id']:e for e in want['events']}
            for event in got['events']:
                assert event['log_id'] in wants, 'Unknown event in trace'
                equivalent(event,wants[event['log_id']],0)
                assert json_equal(event['attributes'],wants[event['log_id']]['attributes'])
            if sorted(e['log_id'] for e in got['events'])!=sorted(wants):
                raise RequirementNotObserved('Event membership is incomplete; complete event ordering is not observable')
            assert [e['log_id'] for e in got['events']]==[e['log_id'] for e in want['events']]
    if fr=='FR-06':
        for got,want in _trace_pairs(actual['traces'],traces):
            pairs=want['warning_ids'];assert len(got['warnings'])==len(pairs)
            for message,pair in zip(got['warnings'],pairs):
                assert message.strip() and all(names_id(message,i) for i in pair)
    if fr=='FR-07':
        equivalent(actual['orphans'],orphans,0)
        for orphan in orphans:
            tid=next(e['trace_id'] for e in input_data['logs'] if e['log_id']==orphan['log_id'])
            assert sum(e['log_id']==orphan['log_id'] for t in actual['traces'] if t['trace_id']==tid for e in t['events'])==1
    if fr=='FR-08':
        equivalent(actual['stats'],stats,0)
        assert [t['trace_id'] for t in actual['traces']]==[t['trace_id'] for t in traces]
        for got,want in zip(actual['traces'],traces):assert got['event_count']==want['event_count']
    if fr=='FR-09' and not input_data['logs']:
        assert actual['traces']==actual['orphans']==[];equivalent(actual['stats'],stats,0)
