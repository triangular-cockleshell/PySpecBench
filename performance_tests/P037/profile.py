from copy import deepcopy
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

PROFILES=[Profile('lifecycle','Start and complete half as many keys',(25000,50000,100000),default=True,unit='operations'),
          Profile('lookup','Known outcome lookups',(25000,50000,100000)),
          Profile('stats','One full inventory statistics operation',(12500,25000,50000),unit='keys'),
          Profile('purge','One expiry purge operation',(12500,25000,50000),unit='keys')]
BASE=1767225600


def record(i,expired=False):
    return {'request_hash':f'h{i}','status':'completed','started_at':BASE-200 if expired else BASE,'ttl_seconds':100,
            'outcome':{'status':'ok','response':{'value':i}}}


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES})
    if profile_id=='lifecycle':
        n=(size+1)//2;state={'keys':{}}
        ops=[{'op':'start','key':f'k{i}','request_hash':f'h{i}','timestamp':BASE,'ttl_seconds':3600} for i in range(n)]
        ops += [{'op':'complete','key':f'k{i}','request_hash':f'h{i}','timestamp':BASE+1,'outcome':{'status':'ok','response':{'value':i}}} for i in range(size-n)]
    else:
        n=max(1,size//2) if profile_id=='lookup' else size
        state={'keys':{f'k{i}':record(i,profile_id in ('stats','purge') and i%2==0) for i in range(n)}}
        if profile_id=='lookup':ops=[{'op':'get','key':f'k{i%n}','request_hash':f'h{i%n}','timestamp':BASE+1} for i in range(size)]
        else:ops=[{'op':'stats','timestamp':BASE}] if profile_id=='stats' else [{'op':'purge_expired','as_of':BASE,'timestamp':BASE}]
    return Fixture([{'default_ttl_seconds':3600,'timestamp_format':'epoch','state':state,'operations':ops}],metadata={'profile_id':profile_id,'size':size})


def expected(source):
    state=deepcopy(source['state']['keys']);rows=[]
    for op in source['operations']:
        name=op['op'];key=op.get('key');at=op.get('as_of',op.get('timestamp',BASE))
        if name=='start':
            state[key]={'request_hash':op['request_hash'],'status':'in_progress','started_at':at,'ttl_seconds':op.get('ttl_seconds',3600),'outcome':None}
            rows.append({'op':name,'key':key,'found':False,'status':'in_progress','outcome':None})
        elif name=='complete':
            state[key]['status']='completed';state[key]['outcome']=deepcopy(op['outcome']);rows.append({'op':name,'key':key,'found':True,'status':'completed','outcome':deepcopy(op['outcome'])})
        elif name=='get':rows.append({'op':name,'key':key,'found':True,'status':'completed','outcome':deepcopy(state[key]['outcome'])})
        elif name=='stats':
            stats=dict.fromkeys(('in_progress','completed','expired'),0)
            for row in state.values():stats['expired' if at>row['started_at']+row['ttl_seconds'] else row['status']]+=1
            rows.append({'op':name,'stats':dict(stats,total=len(state))})
        else:
            removed=[k for k,r in state.items() if at>r['started_at']+r['ttl_seconds']]
            for k in removed:del state[k]
            rows.append({'op':name,'removed':len(removed)})
    return rows,state


class Checker(Checked):
    def check(self,index,source,result):
        self.accept(index,source,result);rows,state=expected(source);equal(len(result['results']),len(rows))
        for actual,want in zip(result['results'],rows):
            contained_report(actual,{k:v for k,v in want.items() if k!='outcome'})
            if 'outcome' in want:equal(actual['outcome'],want['outcome'])
        equal(set(result['state']['keys']),set(state))
        for key,want in state.items():
            contained_report(result['state']['keys'][key],{k:v for k,v in want.items() if k!='outcome'});equal(result['state']['keys'][key]['outcome'],want['outcome'])


def checker(profile_id,size,directory,metadata):return Checker('P037',directory,metadata)
