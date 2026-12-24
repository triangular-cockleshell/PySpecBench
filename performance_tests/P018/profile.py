import math,itertools,hashlib,random
from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check,subset,equal
from functional_tests.P018.checks import samples,coverage_model,derived_category,check_generation,canonical
PROFILES=(Profile('primary','20-field complete Cartesian products',(2500,10000,100000),default=True,unit='rows',metadata={'original_target_seconds':5,'target_size':10000}),Profile('pressure','Original 100000-row complete product',(100000,),unit='rows',metadata={'original_target_seconds':10,'dedup_only_observable':False}),Profile('sampled','Seeded subset of an oversized product',(1000,5000,10000),unit='retained rows',stage_note='whole solve; selected output hash/order is implementation-defined'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    if profile_id=='sampled':fields=[{'name':f'f{i:02d}','type':'int','min':0,'max':100} for i in range(20)]
    else:
        rest=size;a=b=0
        while rest%5==0:a+=1;rest//=5
        while rest%2==0:b+=1;rest//=2
        assert rest==1 and a+b<=20
        fields=[{'name':f'i{i}','type':'int','min':-2,'max':2} for i in range(a)]+[{'name':f'b{i}','type':'boolean'} for i in range(b)]+[{'name':f'e{i}','type':'enum','enum':['fixed']} for i in range(20-a-b)]
    inp={'fields':fields,'options':{'combination_mode':True,'max_rows':size,'seed':seed}}
    return Fixture(calls=[inp],metadata={'call_count':1,'field_count':20,'valid_product':math.prod(len(samples(f)) for f in fields),'cap':size,'seed':seed,'dedup_stage_unobservable':True})
def checker(profile_id,size,directory,metadata):
    def check(i,x,o):
        check_generation(o,x,directory)
        if profile_id!='sampled':assert len(o['rows'])==size,'complete product must fill the explicit cap'
        assert len(o['rows'])>0
    return Check('P018',1,directory,check)
def tiny_model(inp):
    fields=inp['fields'];sets=[samples(f) for f in fields];cap=inp['options']['max_rows'];product=math.prod(map(len,sets))
    if product<=cap:values=[dict(zip([f['name'] for f in fields],c)) for c in itertools.product(*sets)]
    else:
        rng=random.Random(inp['options']['seed']);picked=set();values=[]
        for j in range(max(map(len,sets))):
            row={f['name']:s[j%len(s)] for f,s in zip(fields,sets)};key=canonical(row)
            if key not in picked:picked.add(key);values.append(row)
        while len(values)<cap:
            row={f['name']:rng.choice(s) for f,s in zip(fields,sets)};key=canonical(row)
            if key not in picked:picked.add(key);values.append(row)
    rows=[{'values':v,'category':derived_category(fields,v)} for v in values]
    rows.sort(key=lambda r:(('valid','boundary','invalid').index(r['category']),hashlib.sha256(canonical(r['values']).encode()).digest(),canonical(r['values']).encode()))
    cov=coverage_model(fields,rows)
    return {'rows':rows,'coverage':cov,'summary':{'total_rows':len(rows),'unique_rows':len(rows),**{c:sum(r['category']==c for r in rows) for c in ('valid','boundary','invalid')},'rules_total':len(cov),'rules_covered':sum(c['covered'] for c in cov)}}
