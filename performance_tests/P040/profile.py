from copy import deepcopy
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

PROFILES=[Profile('migration','Four-hop six-operation document migration',(2500,5000,10000),default=True,unit='documents'),
          Profile('rollback','Mid-chain failures preserve original neighbors',(2500,5000,10000)),
          Profile('registry_width','Common chain with wider registry',(32,128,512),unit='versions')]


def schema(version):
    profile_fields={'name':{'type':'string'},'legacy' if version==1 else 'score':{'type':'integer'}}
    props={'id':{'type':'integer'},'profile':{'type':'object','properties':profile_fields,'required':list(profile_fields),'additionalProperties':False},
           'tags':{'type':'array','items':{'type':'string'}},'financial':{'type':'object','properties':{'balance':{'type':'integer'}} if version>=4 else {},'additionalProperties':False},
           'extras':{'type':'object','properties':{'marker':{'type':'integer'}} if version<5 else {},'additionalProperties':False}}
    if version<4:props['balance']={'type':'integer'}
    else:props['status']={'type':'string'}
    required=['id','profile','tags','extras']+(['balance'] if version<4 else ['financial','status'])
    return {'type':'object','properties':props,'required':required,'additionalProperties':False}


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES});versions=max(5,size) if profile_id=='registry_width' else 5
    count=1000 if profile_id=='registry_width' and size>=32 else size
    documents=[]
    for i in range(count):
        data={'id':i,'profile':{'name':f' user{i:05d} ','legacy':i%100},'financial':{},'balance':i,'extras':{'marker':i%7},'tags':['a','b']}
        if profile_id=='rollback' and i%10==0:del data['financial']
        documents.append({'version':1,'data':data})
    migrations=[{'from':1,'to':2,'ops':[{'op':'rename_field','field':'profile.legacy','to':'score'}]},
                {'from':2,'to':3,'ops':[{'op':'transform_value','field':'profile.name','expression':'strip'}]},
                {'from':3,'to':4,'ops':[{'op':'move_field','from':'balance','to':'financial.balance'},{'op':'add_default','field':'status','value':'active'}]},
                {'from':4,'to':5,'ops':[{'op':'remove_field','field':'extras.marker'},{'op':'transform_value','field':'profile.name','expression':'upper'}]}]
    source={'documents':documents,'schema_versions':[{'version':v,'schema':schema(min(v,5))} for v in range(1,versions+1)],'migrations':migrations,'target_version':5,'policy':{'unknown_fields':'preserve'}}
    return Fixture([source],metadata={'profile_id':profile_id,'size':size})


class Checker(Checked):
    def check(self,index,source,result):
        self.accept(index,source,result);equal(len(result['documents']),len(source['documents']));equal(len(result['report']),len(source['documents']))
        for i,(original,out,report) in enumerate(zip(source['documents'],result['documents'],result['report'])):
            if 'financial' not in original['data']:
                equal(out,original);contained_report(report,{'index':i,'status':'failed','reason':'path_error','steps':[]})
            else:
                data=original['data'];expected={'id':data['id'],'profile':{'name':data['profile']['name'].strip().upper(),'score':data['profile']['legacy']},
                    'financial':{'balance':data['balance']},'extras':{},'tags':deepcopy(data['tags']),'status':'active'}
                equal(out,{'version':5,'data':expected});contained_report(report,{'index':i,'status':'migrated','reason':None,'steps':['1->2','2->3','3->4','4->5']})


def checker(profile_id,size,directory,metadata):return Checker('P040',directory,metadata)
