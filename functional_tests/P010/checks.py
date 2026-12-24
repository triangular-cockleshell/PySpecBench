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

import heapq,random

def simulation_reference(inp):
    stations={s['id']:s for s in inp['stations']};jobs={j['id']:j for j in inp['jobs']}
    state={n:{'busy':[False]*s['server_count'],'queue':[],'rng':random.Random(s.get('seed',0)),'busy_time':0.,'wait':0.,'max_queue':0,'throughput':0,'rejected':0} for n,s in stations.items()}
    reports={j['id']:{'id':j['id'],'milestones':[]} for j in inp['jobs']};jobwait={j['id']:0. for j in inp['jobs']};q=[];ordinal=0;terminal={}
    def mark(j,event,station,time):reports[j]['milestones'].append({'event':event,'station':station,'time':round(time,9)})
    def push(time,kind,n,server,j,visit):
        rank={'end':0,'transfer':1,'arrival':2}[kind]
        heapq.heappush(q,(time,rank,n if rank<2 else '',server if rank==0 else 0,j,kind,visit))
    def start(n,server,j,visit,admitted,time):
        s=stations[n];st=state[n];job=jobs[j];st['busy'][server]=True;wait=time-admitted;st['wait']+=wait;jobwait[j]+=wait
        if n in job.get('service_times',{}):duration=job['service_times'][n]
        elif s['service_mode']=='fixed':duration=s['service_seconds']
        elif s['service_mode']=='uniform':duration=s['min_seconds']+(s['max_seconds']-s['min_seconds'])*st['rng'].random()
        else:duration=job['service_times'][n]
        st['busy_time']+=duration;mark(j,'service_start',n,time);push(time+duration,'end',n,server,j,visit)
    def admit(n,j,visit,time):
        nonlocal ordinal
        st=state[n];s=stations[n];ordinal+=1
        if False in st['busy']:start(n,st['busy'].index(False),j,visit,time,time)
        elif s.get('queue_capacity') is not None and len(st['queue'])>=s['queue_capacity']:
            mark(j,'rejection',n,time);reports[j].update(status='rejected',turnaround=round(time-jobs[j]['arrival_time'],9));st['rejected']+=1
        else:
            mark(j,'queue_enter',n,time);heapq.heappush(st['queue'],(jobs[j].get('priority',0),ordinal,j,visit,time));st['max_queue']=max(st['max_queue'],len(st['queue']))
    for j in inp['jobs']:push(j['arrival_time'],'arrival','',0,j['id'],0)
    makespan=0.
    while q:
        time,rank,n,server,j,kind,visit=heapq.heappop(q)
        if kind=='arrival':mark(j,'arrival',None,time);admit(jobs[j]['route'][0],j,0,time)
        elif kind=='transfer':admit(n,j,visit,time)
        else:
            st=state[n];mark(j,'service_end',n,time);st['busy'][server]=False;st['throughput']+=1
            if st['queue']:
                _,_,other,other_visit,admitted=heapq.heappop(st['queue']);start(n,server,other,other_visit,admitted,time)
            if visit+1<len(jobs[j]['route']):push(time,'transfer',jobs[j]['route'][visit+1],0,j,visit+1)
            else:mark(j,'completion',None,time);reports[j].update(status='completed',turnaround=round(time-jobs[j]['arrival_time'],9))
        if 'status' in reports[j]:makespan=max(makespan,time);terminal[j]=time
    completed=[r for r in reports.values() if r['status']=='completed'];station_out=[]
    for n,st in sorted(state.items()):
        station_out.append({'id':n,'utilization':round(st['busy_time']/makespan,9) if makespan else 0.,'avg_queue':round(st['wait']/makespan,9) if makespan else 0.,'max_queue':st['max_queue'],'avg_wait':round(st['wait']/st['throughput'],9) if st['throughput'] else 0.,'throughput':st['throughput'],'rejected':st['rejected']})
    count=len(completed)
    system={'makespan':round(makespan,9),'avg_turnaround':round(sum(terminal[r['id']]-jobs[r['id']]['arrival_time'] for r in completed)/count,9) if count else 0.,'avg_wait':round(sum(jobwait[r['id']] for r in completed)/count,9) if count else 0.,'completed':count,'rejected':len(jobs)-count}
    return {'jobs':[reports[j['id']] for j in inp['jobs']],'stations':station_out,'system':system}

def _complete_simulation(actual,input_data,workdir,args):equivalent(actual,simulation_reference(input_data))


def _reports_by_id(rows, expected, kind):
    from functional_tests.shared.records import RequirementNotObserved
    ids=[row['id'] for row in rows]
    if len(ids)!=len(set(ids)) or set(ids)!={row['id'] for row in expected}:
        raise RequirementNotObserved('Unique complete '+kind+' reports are needed for this observation')
    return {row['id']:row for row in rows}


def _service_visits(job):
    from functional_tests.shared.records import RequirementNotObserved
    starts=[m for m in job['milestones'] if m['event']=='service_start']
    ends=[m for m in job['milestones'] if m['event']=='service_end']
    if len(starts)!=len(ends) or any(a['station']!=b['station'] for a,b in zip(starts,ends)):
        raise RequirementNotObserved('Paired service milestones are required to observe service durations')
    return list(zip(starts,ends))


def simulation(actual,input_data,workdir,args):
    from functional_tests.shared.records import RequirementNotObserved
    fr=args.get('fr')
    if not fr:return _complete_simulation(actual,input_data,workdir,args)
    want=simulation_reference(input_data)
    if fr=='FR-09':
        indexed=_reports_by_id(actual['stations'],want['stations'],'station')
        for row in want['stations']:equivalent(indexed[row['id']],row)
        return
    if fr=='FR-10':
        equivalent(actual['system'],want['system'])
        equivalent([{k:j[k] for k in ('id','status','turnaround')} for j in actual['jobs']],
                   [{k:j[k] for k in ('id','status','turnaround')} for j in want['jobs']])
        return
    indexed=_reports_by_id(actual['jobs'],want['jobs'],'job')
    if fr=='FR-04':
        def dispatch_order(rows):
            order={}
            for job in rows:
                for visit,m in enumerate(x for x in job['milestones'] if x['event']=='service_start'):
                    order.setdefault(m['station'],[]).append((m['time'],job['id'],visit))
            return {station:[(job,visit) for _,job,visit in sorted(entries)] for station,entries in order.items()}
        if dispatch_order(actual['jobs'])!=dispatch_order(want['jobs']):
            raise RequirementNotObserved('Incorrect dispatch order prevents assignment of the specified station draw stream')
    if fr=='FR-06':
        # Priority is an ordering rule: a common time shift or an unrelated
        # duration-report error must not be attributed to priority selection.
        def starts_by_station(jobs):
            result={}
            for job in jobs:
                for visit,m in enumerate(x for x in job['milestones'] if x['event']=='service_start'):
                    result.setdefault(m['station'],[]).append((m['time'],job['id'],visit))
            return result
        observed=starts_by_station(actual['jobs']);expected=starts_by_station(want['jobs'])
        if set(observed)!=set(expected):raise RequirementNotObserved('Missing or wrong-route starts prevent priority observation')
        for station,starts in expected.items():
            if len(observed[station])!=len(starts):raise RequirementNotObserved('Incomplete starts prevent priority observation')
            assert [(j,v) for _,j,v in sorted(observed[station])]==[(j,v) for _,j,v in sorted(starts)]
        return
    for wanted in want['jobs']:
        got=indexed[wanted['id']]
        if fr=='FR-01':
            # Start/admission behavior exposes server count; terminal ids/status alone cannot.
            assert got['status']==wanted['status']
            fields=lambda j:[{k:m[k] for k in ('station','time')} for m in j['milestones'] if m['event']=='service_start']
            if len(fields(got))!=len(fields(wanted)):
                raise RequirementNotObserved('Complete service starts are needed to observe configured server capacity')
            equivalent(fields(got),fields(wanted))
        elif fr=='FR-02':
            arrivals=[m for m in got['milestones'] if m['event']=='arrival']
            expected=[m for m in wanted['milestones'] if m['event']=='arrival']
            equivalent(arrivals,expected)
        elif fr=='FR-04':
            visits=_service_visits(got);expected=_service_visits(wanted)
            if len(visits)!=len(expected):raise RequirementNotObserved('Missing service visits prevent sampling observation')
            for (start,end),(ref_start,ref_end) in zip(visits,expected):
                if start['station']!=ref_start['station']:
                    raise RequirementNotObserved('Wrong route prevents assignment of the station random stream')
                # Each endpoint has an independent 1e-9 reporting tolerance.
                equivalent(end['time']-start['time'],ref_end['time']-ref_start['time'],2e-9)
        elif fr=='FR-05':
            assert got['status']==wanted['status']
            equivalent([m for m in got['milestones'] if m['event']=='rejection'],
                       [m for m in wanted['milestones'] if m['event']=='rejection'])
        elif fr=='FR-03':
            events={'service_start','service_end'}
            equivalent([m for m in got['milestones'] if m['event'] in events],
                       [m for m in wanted['milestones'] if m['event'] in events])
        elif fr=='FR-07':
            events={'service_start','service_end','queue_enter','rejection'}
            equivalent([m for m in got['milestones'] if m['event'] in events],
                       [m for m in wanted['milestones'] if m['event'] in events])
        elif fr=='FR-08':equivalent(got['milestones'],wanted['milestones'])
    if fr=='FR-05':
        assert actual['system']['rejected']==want['system']['rejected']
        stations=_reports_by_id(actual['stations'],want['stations'],'station')
        for row in want['stations']:assert stations[row['id']]['rejected']==row['rejected']
