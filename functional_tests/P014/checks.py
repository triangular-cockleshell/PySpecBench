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

def matches(pattern,topic):
    p=pattern.split('.'); t=topic.split('.')
    if p[-1]=='**':return t[:len(p)-1]==p[:-1] and len(t)>=len(p)-1
    if p[-1]=='*':return len(t)==len(p) and t[:-1]==p[:-1]
    return p==t

def bus_reference(inp):
    subs=inp.get('subscriptions',[]);events=inp.get('events',[]);accepted=[];first={};skipped=[];delivered={s['id']:set() for s in subs};active={}
    def activate(boundary):
        for s in subs:
            if s.get('after_event',0)!=boundary:continue
            start=s.get('from_offset',len(accepted)+1);active[s['id']]=start
            for off,e in enumerate(accepted,1):
                if off>=start and any(matches(p,e['topic']) for p in s['patterns']):delivered[s['id']].add(off)
    activate(0)
    for raw,e in enumerate(events,1):
        if e['id'] in first:skipped.append({'id':e['id'],'original_offset':first[e['id']]})
        else:
            accepted.append(e);off=len(accepted);first[e['id']]=off
            for s in subs:
                if s['id'] in active and off>=active[s['id']] and any(matches(p,e['topic']) for p in s['patterns']):delivered[s['id']].add(off)
        activate(raw)
    for replay in inp.get('replays',[]):
        s=next(s for s in subs if s['id']==replay['id'])
        delivered[s['id']].update(off for off,e in enumerate(accepted,1) if off>=replay['from_offset'] and any(matches(p,e['topic']) for p in s['patterns']))
    counts={}
    for offsets in delivered.values():
        for off in offsets:topic=accepted[off-1]['topic'];counts[topic]=counts.get(topic,0)+1
    return {'deliveries':{sid:[accepted[off-1]['id'] for off in sorted(offsets)] for sid,offsets in delivered.items()},'offsets':{sid:max(offsets,default=0) for sid,offsets in delivered.items()},'topic_counts':dict(sorted(counts.items())),'undelivered':[e['id'] for e in accepted if not any(matches(p,e['topic']) for s in subs for p in s['patterns'])],'duplicates_skipped':skipped}

def _complete_bus(actual,input_data,workdir,args):
    want=bus_reference(input_data);equivalent(actual,want,0)
    assert set(actual['topic_counts'])==set(want['topic_counts']), 'Topic count keys must come from delivered pairs'
    assert set(actual['deliveries'])==set(want['deliveries'])
    assert set(actual['offsets'])==set(want['offsets'])


def _accepted_events(input_data):
    first={}
    for event in input_data.get('events',[]):first.setdefault(event['id'],event)
    return first


def _delivery_maps(actual,input_data):
    from functional_tests.shared.records import RequirementNotObserved
    ids=[s['id'] for s in input_data.get('subscriptions',[])]
    if set(actual['deliveries'])!=set(ids):
        raise RequirementNotObserved('A delivery list for each declared subscriber is required')
    return actual['deliveries']


def bus(actual,input_data,workdir,args):
    from functional_tests.shared.records import RequirementNotObserved
    fr=args.get('fr')
    if not fr:return _complete_bus(actual,input_data,workdir,args)
    want=bus_reference(input_data)
    if fr=='FR-01':
        equivalent(actual['duplicates_skipped'],want['duplicates_skipped'],0);return
    if fr=='FR-07':equivalent(actual['undelivered'],want['undelivered'],0);return
    if fr not in ('FR-02','FR-03','FR-04','FR-05','FR-06','FR-09'):
        raise AssertionError('No successful-output check is defined for '+str(fr))
    deliveries=_delivery_maps(actual,input_data)
    if fr=='FR-02':
        # Matching membership is independent of delivery multiplicity and order (FR-03).
        for sid,values in deliveries.items():assert set(values)==set(want['deliveries'][sid])
    elif fr in ('FR-03','FR-05','FR-06'):
        for sid,values in deliveries.items():
            if fr=='FR-05' and sid not in {r['id'] for r in input_data.get('replays',[])}:continue
            equivalent(values,want['deliveries'][sid],0)
        if fr=='FR-05':
            # FR-05 expressly includes replay-idempotent counts, not offset values.
            assert set(actual['topic_counts'])==set(want['topic_counts'])
            equivalent(actual['topic_counts'],want['topic_counts'],0)
    elif fr=='FR-04':
        positions={eid:i for i,eid in enumerate(_accepted_events(input_data),1)}
        for sid,values in deliveries.items():
            if any(eid not in positions for eid in values):
                raise RequirementNotObserved('Unknown delivered ids prevent independent offset accounting')
            assert sid in actual['offsets']
            equivalent(actual['offsets'][sid],max((positions[eid] for eid in values),default=0),0)
        equivalent(actual['duplicates_skipped'],want['duplicates_skipped'],0)
    elif fr=='FR-09':
        ids=[s['id'] for s in input_data.get('subscriptions',[])]
        assert list(deliveries)==list(actual['offsets'])==ids
        accepted=_accepted_events(input_data);counts={}
        for values in deliveries.values():
            for eid in set(values):
                if eid not in accepted:raise RequirementNotObserved('Unknown delivered id has no source topic')
                topic=accepted[eid]['topic'];counts[topic]=counts.get(topic,0)+1
        assert list(actual['topic_counts'])==sorted(counts)
        equivalent(actual['topic_counts'],counts,0)
        positions={eid:i for i,eid in enumerate(accepted)}
        if any(eid not in positions for eid in actual['undelivered']):
            raise RequirementNotObserved('Unknown undelivered id prevents publish-order observation')
        assert actual['undelivered']==sorted(actual['undelivered'],key=positions.__getitem__)
        # Duplicate diagnostic ordering is part of FR-09, independent of offsets.
        assert [x['id'] for x in actual['duplicates_skipped']]==[x['id'] for x in want['duplicates_skipped']]
