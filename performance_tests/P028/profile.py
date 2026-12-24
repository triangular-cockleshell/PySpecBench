"""Interval profiles: actual whole solve, never a fabricated phase difference."""
from bisect import bisect_left, bisect_right
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
import random
from performance_tests.shared.profile import Profile, Fixture, require, equal, contained_report
from performance_tests.P028.support import Checked, positive

BASE = 1767225600000
SIZES = (50000, 100000, 200000)
PROFILES = [Profile('point', 'Point queries including ingest', SIZES, default=True, unit='intervals',
                    metadata={'workload_class':'primary','original_point_target_seconds':2,'independent_query_phase':'unavailable'},
                    stage_note='whole solve includes ingest/index/queries; not independent point-query timing'),
            Profile('ingest', 'Ingest with empty query list', SIZES, metadata={'ready_index_not_proven':True}),
            Profile('window', 'Bounded four-record windows', SIZES),
            Profile('aggregate', 'Bounded exact aggregate windows', SIZES),
            Profile('coverage', 'Dense interval coverage', (25000,50000,100000)),
            Profile('gaps', 'Dense interval gaps', (25000,50000,100000)),
            Profile('merge', 'Overlapping component merge', (25000,50000,100000))]


def stamp(ms):
    return (datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(milliseconds=ms)).isoformat(timespec='microseconds').replace('+00:00','Z')


def build(profile_id, size, directory, seed):
    positive(size); require(profile_id in {p.id for p in PROFILES})
    dense = profile_id in ('coverage','gaps','merge')
    series = 1 if dense else min(100, max(1,size//2))
    rows = [{'id':f'i{i:09d}','series':f's{i%series:03d}','start':BASE+(i//series)*(1 if dense else 10),
             'end':BASE+(i//series)*(1 if dense else 10)+(10 if dense else 4),'value':i%101} for i in range(size)]
    random.Random(seed).shuffle(rows)
    queries=[]
    if profile_id in ('coverage','gaps','merge'):
        count=1 if profile_id=='merge' else min(100,max(1,size//1000))
        kind='window' if profile_id=='merge' else profile_id
        queries=[{'id':f'q{i}','type':kind,'series':'s000','start':BASE,'end':BASE+size+10+i} for i in range(count)]
    elif profile_id!='ingest':
        for i in range(max(1,size//20)):
            s=i%series; available=(size-1-s)//series+1
            j=(37*(i//series)+17*s)%max(1,available-3)
            q={'id':f'q{i}','type':profile_id if profile_id!='point' else 'point','series':f's{s:03d}'}
            if profile_id=='point': q['at']=BASE+10*j+(2 if (i//series)%2==0 else 4)
            else:
                q.update(start=BASE+10*j,end=BASE+10*j+34)
                if profile_id=='aggregate': q['op']=('sum','avg','min','max','count')[i%5]
            queries.append(q)
    source={'dataset':rows,'options':{'merge_overlaps':profile_id=='merge','default_value':None},'queries':queries}
    return Fixture([source], metadata={'profile_id':profile_id,'size':size,'series':series})


class Checker(Checked):
    def check(self,index,input_data,result):
        self.accept(index,input_data,result)
        contained_report(result['summary'], {'intervals_ingested':len(input_data['dataset']),
                         'series_count':len({r['series'] for r in input_data['dataset']})})
        groups={}
        for row in input_data['dataset']:groups.setdefault(row['series'],[]).append(row)
        for name,rows in groups.items():
            rows.sort(key=lambda r:(r['start'],r['id']))
            if input_data['options']['merge_overlaps']:
                merged=[]
                for row in rows:
                    if merged and row['start']<=merged[-1]['end']:merged[-1]['end']=max(merged[-1]['end'],row['end'])
                    else:merged.append(dict(row))
                groups[name]=merged
        starts={s:[r['start'] for r in rows] for s,rows in groups.items()}
        ends={s:[r['end'] for r in rows] for s,rows in groups.items()}
        equal(len(result['results']),len(input_data['queries']))
        for query,out in zip(input_data['queries'],result['results']):
            contained_report(out,{k:query[k] for k in ('id','type','series')}); require(out['error'] is None)
            rows=groups[query['series']]; s=starts[query['series']]; e=ends[query['series']]
            if query['type']=='point':
                lo=bisect_right(e,query['at']); hi=bisect_right(s,query['at'])
            else:lo=bisect_right(e,query['start']); hi=bisect_left(s,query['end'])
            selected=rows[lo:hi]
            if query['type'] in ('point','window'):
                equal(out['data'],[{k:(stamp(r[k]) if k in ('start','end') else r[k]) for k in ('id','start','end','value')} for r in selected])
            elif query['type']=='aggregate':
                values=[r['value'] for r in selected]; op=query['op']
                expected=len(values) if op=='count' else None if not values else {'sum':sum,'avg':lambda v:sum(v)/len(v),'min':min,'max':max}[op](values)
                equal(out['count'],len(values)); equal(out['value'],expected)
            else:
                union=[]
                for row in selected:
                    a=max(row['start'],query['start']); b=min(row['end'],query['end'])
                    if union and a<=union[-1][1]:union[-1][1]=max(union[-1][1],b)
                    else:union.append([a,b])
                if query['type']=='coverage':
                    covered=sum(b-a for a,b in union)
                    rounded=lambda value:float(value.quantize(Decimal('.000001'),rounding=ROUND_HALF_EVEN))
                    equal(out['covered_duration'],rounded(Decimal(covered)/1000)); equal(out['coverage_ratio'],rounded(Decimal(covered)/Decimal(query['end']-query['start'])))
                else:
                    gaps=[];cursor=query['start']
                    for a,b in union:
                        if cursor<a:gaps.append({'start':stamp(cursor),'end':stamp(a),'duration':(a-cursor)/1000})
                        cursor=max(cursor,b)
                    if cursor<query['end']:gaps.append({'start':stamp(cursor),'end':stamp(query['end']),'duration':(query['end']-cursor)/1000})
                    contained_report(out['gaps'],gaps)


def checker(profile_id,size,directory,metadata):return Checker('P028',directory,metadata)
