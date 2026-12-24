from performance_tests.shared.profile import Profile,Fixture
from performance_tests.P015.common import Check
from functional_tests.P022.checks import check_validation,errors,pointer
PROFILES=(Profile('primary','Moderate schema / mixed instances',(2500,5000,10000),default=True,unit='instances'),Profile('pressure','Original 10000-instance target',(10000,),unit='instances',metadata={'original_target_seconds':15}),Profile('pattern_growth','Supported ambiguous quantified atoms',(32,128,512),unit='string characters',timeout_seconds=30),Profile('pattern_linear','One-atom matching up to 1MiB',(4096,65536,1048576),unit='string characters'),Profile('array_growth','Fixed-schema nested instance size',(1000,5000,10000),unit='array items'))
def build(profile_id,size,directory,seed):
    assert profile_id in {p.id for p in PROFILES} and type(size) is int and size>0, 'unknown profile or invalid size'
    if profile_id=='pattern_growth':inp={'schema':{'type':'string','pattern':'^a*a*a*a*a*a*b$'},'instances':['a'*size+'!']}
    elif profile_id=='pattern_linear':inp={'schema':{'type':'string','pattern':'^a*$'},'instances':['a'*size]}
    elif profile_id=='array_growth':inp={'schema':{'type':'array','items':{'type':'object','properties':{'n':{'type':'integer','minimum':0}},'required':['n'],'additionalProperties':False}},'instances':[[{'n':i} for i in range(size)]]}
    else:
        schema={'type':'object','properties':{'id':{'type':'integer','minimum':1},'name':{'type':'string','pattern':'^n[0-9]+$','minLength':2,'maxLength':30},'tags':{'type':'array','items':{'enum':['a','b','c']},'uniqueItems':True,'maxItems':3},'active':{'type':'boolean'},'cost':{'type':'number','minimum':0,'multipleOf':.01},'meta':{'type':'object','properties':{'region':{'enum':['eu','us']},'mode':{'const':'prod'}},'required':['region','mode'],'additionalProperties':False},'choice':{'oneOf':[{'type':'integer'},{'type':'string'}]}},'required':['id','name','meta'],'additionalProperties':False}
        rows=[]
        for i in range(size):
            row={'id':i+1,'name':f'n{i}','tags':['a','b'],'active':bool(i%2),'cost':(i%10000)/100,'meta':{'region':'eu','mode':'prod'},'choice':i}
            if i%5==0:row.pop('id')
            rows.append(row)
        inp={'schema':schema,'instances':rows,'mode':'all_errors'}
    return Fixture(calls=[inp],metadata={'call_count':1,'seed':seed,'schema_size_fixed':True,'regex_subset':'P022 v2.3','output_errors_bounded':True})
def checker(profile_id,size,directory,metadata):
    def verify(i,inp,out):
        assert len(out['results'])==len(inp['instances'])
        if profile_id=='pattern_growth':assert out['results'][0]['valid'] is False and [(e['path'],e['keyword']) for e in out['results'][0]['errors']]==[('','pattern')]
        else:check_validation(out,inp,directory)
    return Check('P022',1,directory,verify)
def tiny_model(inp):
    results=[]
    for v in inp['instances']:
        want=errors(inp['schema'],v)
        results.append({'valid':not want,'errors':[{'path':pointer(p),'keyword':k,'message':k} for p,k in want]})
    return {'results':results}
