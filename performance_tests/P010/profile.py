"""Independent heap event oracle, including queue/rejection and seeded uniform services."""
import heapq, random
from collections import defaultdict
from fractions import Fraction
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, contained_report

PROFILES=(
    Profile('routes','Fifty two-server stations and three visits per job',(25000,50000,100000),default=True,unit='jobs',metadata={'target_seconds':10,'stations':50,'visits_per_job':3,'arrival_batch':50,'batch_interval':2}),
    Profile('queues','Priority queues with bounded waiting and transfer rejection',(5000,25000,50000),unit='jobs',metadata={'target_seconds':None,'stations':10,'queue_capacity':8}),
    Profile('uniform','Seeded service and zero-time overrides',(5000,25000,50000),unit='jobs',metadata={'target_seconds':None,'stations':5}),
    Profile('stress','Larger three-visit routing workload',(200000,),kind='stress',unit='jobs',metadata={'target_seconds':None,'stress':True}),
)
def _input(profile_id,size,seed):
    count=50 if profile_id in ('routes','stress') else (10 if profile_id=='queues' else 5)
    stations=[{'id':f's{i:03}','server_count':2,'service_mode':'fixed','service_seconds':1} for i in range(count)]
    if profile_id=='queues':
        for st in stations:st['queue_capacity']=8
    if profile_id=='uniform':
        stations=[{'id':f's{i:03}','server_count':2,'service_mode':'uniform','min_seconds':.5,'max_seconds':1.5,'seed':seed+i} for i in range(count)]
    jobs=[]
    for i in range(size):
        j=i%count
        route=[f's{j:03}',f's{(j+1)%count:03}',f's{(j+7)%count:03}'] if count==50 else [f's{j:03}',f's{(j+1)%count:03}']
        job={'id':f'j{i:09}','arrival_time':2*(i//count) if count==50 else (i//100 if profile_id=='queues' else i*4),'route':route,'priority':i%7}
        if profile_id=='uniform' and i%10==0:job['service_times']={route[0]:0}
        jobs.append(job)
    return {'stations':stations,'jobs':jobs}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size,seed)
    return Fixture([inp],metadata={'jobs':size,'stations':len(inp['stations']),'visits':sum(len(j['route']) for j in inp['jobs']),'seed':seed})

def reference(inp):
    jobs={j['id']:j for j in inp['jobs']};stations={s['id']:s for s in inp['stations']};out={j['id']:{'id':j['id'],'milestones':[]} for j in inp['jobs']}
    state={n:{'free':set(range(s['server_count'])),'queue':[],'last':Fraction(0),'area':Fraction(0),'max':0,'busy':Fraction(0),'wait':Fraction(0),'throughput':0,'rejected':0,'rng':random.Random(s.get('seed',0))} for n,s in stations.items()}
    waits=defaultdict(Fraction);turnarounds={};events=[];serial=0;ordinal=0;now=Fraction(0)
    def push(t,phase,station,server,job,event,pos):
        nonlocal serial
        heapq.heappush(events,(t,phase,station,server,job,serial,event,pos));serial+=1
    for job in inp['jobs']:push(Fraction(job['arrival_time']),2,'',-1,job['id'],'arrival',0)
    def milestone(job,event,station):out[job]['milestones'].append({'event':event,'station':station,'time':float(round(now,9))})
    def update(n):
        s=state[n];s['area']+=len(s['queue'])*(now-s['last']);s['last']=now
    def start(n,server,job,pos,admitted):
        s=state[n];spec=stations[n];s['free'].discard(server);wait=now-admitted;waits[job]+=wait;s['wait']+=wait;milestone(job,'service_start',n)
        cfg=jobs[job]
        if n in cfg.get('service_times',{}):duration=Fraction(cfg['service_times'][n])
        elif spec['service_mode']=='fixed':duration=Fraction(spec['service_seconds'])
        else:duration=Fraction(spec['min_seconds']+(spec['max_seconds']-spec['min_seconds'])*s['rng'].random())
        s['busy']+=duration;push(now+duration,0,n,server,job,'end',pos)
    def admit(n,job,pos):
        nonlocal ordinal
        s=state[n];spec=stations[n]
        if s['free']:start(n,min(s['free']),job,pos,now)
        elif spec.get('queue_capacity') is not None and len(s['queue'])>=spec['queue_capacity']:
            milestone(job,'rejection',n);out[job].update(status='rejected',turnaround=float(round(now-Fraction(jobs[job]['arrival_time']),9)));s['rejected']+=1
        else:
            update(n);heapq.heappush(s['queue'],(Fraction(jobs[job].get('priority',0)),ordinal,job,pos,now));ordinal+=1;s['max']=max(s['max'],len(s['queue']));milestone(job,'queue_enter',n)
    while events:
        now,phase,n,server,job,_,event,pos=heapq.heappop(events)
        if event=='arrival':milestone(job,'arrival',None);admit(jobs[job]['route'][0],job,0)
        elif event=='transfer':admit(n,job,pos)
        else:
            s=state[n];milestone(job,'service_end',n);s['throughput']+=1;s['free'].add(server)
            if s['queue']:
                update(n);_,_,waiting,wpos,at=heapq.heappop(s['queue']);start(n,server,waiting,wpos,at)
            if pos+1<len(jobs[job]['route']):push(now,1,jobs[job]['route'][pos+1],-1,job,'transfer',pos+1)
            else:
                milestone(job,'completion',None);turnarounds[job]=now-Fraction(jobs[job]['arrival_time']);out[job].update(status='completed',turnaround=float(round(turnarounds[job],9)))
    def number(v):return float(round(v,9))
    station_results=[]
    for n in sorted(stations):
        s=state[n];update(n);station_results.append({'id':n,'utilization':number(s['busy']/now if now else 0),'avg_queue':number(s['area']/now if now else 0),'max_queue':s['max'],'avg_wait':number(s['wait']/s['throughput'] if s['throughput'] else 0),'throughput':s['throughput'],'rejected':s['rejected']})
    complete=[j for j in jobs if out[j]['status']=='completed'];den=len(complete)
    return {'jobs':[out[j['id']] for j in inp['jobs']],'stations':station_results,'system':{'makespan':number(now),'completed':den,'rejected':len(jobs)-den,'avg_turnaround':number(sum(turnarounds[j] for j in complete)/den if den else 0),'avg_wait':number(sum(waits[j] for j in complete)/den if den else 0)}}

class Checker(BaseChecker):
    def check(self,index,input_data,result):contained_report(result,reference(input_data),numeric_tolerance=1e-9)
def checker(profile_id,size,directory,metadata):return Checker()
