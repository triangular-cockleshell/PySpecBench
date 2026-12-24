from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

PROFILES=[Profile('calls','Schema and eight-matcher calls',(2500,5000,10000),default=True,unit='calls'),
          Profile('mixed_calls','Isolated matcher failures',(2500,5000,10000)),
          Profile('endpoint_width','Fixed calls with wider endpoint table',(16,32,64),unit='endpoints_per_contract')]


def build(profile_id,size,directory,seed):
    positive(size);require(profile_id in {p.id for p in PROFILES});width=size if profile_id=='endpoint_width' else min(32,max(2,size))
    contracts=[]
    for c in range(10):
        endpoints=[]
        for j in range(width):
            request={'type':'object','properties':{'id':{'type':'integer'},'enabled':{'type':'boolean'}},'required':['id','enabled'],'additionalProperties':False}
            response={'type':'object','properties':{'data':{'type':'object','properties':{'id':{'type':'integer'},'tag':{'type':'string'},'score':{'type':'number'}},'required':['id','tag','score'],'additionalProperties':False},'ok':{'type':'boolean'}},'required':['data','ok'],'additionalProperties':False}
            matchers=[{'path':'data.id','matcher':'type','value':'integer'},{'path':'data.tag','matcher':'equals','value':f'tag-{j:03d}'},
                      {'path':'data.tag','matcher':'regex','value':r'^tag-[0-9]{3}$'},{'path':'ok','matcher':'equals','value':True},
                      {'path':'data.id','matcher':'present'},{'path':'missing','matcher':'absent'},
                      {'path':'data','matcher':'type','value':'object'},{'path':'data.score','matcher':'type','value':'number'}]
            endpoints.append({'method':'POST','path':f'/e{j:03d}','request_schema':request,'response_schema':response,'response_matchers':matchers})
        contracts.append({'name':f'c{c:02d}','version':'1.0.0','provider':'provider','consumer':'consumer','endpoints':endpoints})
    count=10000 if profile_id=='endpoint_width' and size>=16 else size
    calls=[{'contract':f'c{i%10:02d}','endpoint_method':'POST','endpoint_path':f'/e{i%width:03d}','label':f'call-{i}',
            'request':{'id':i,'enabled':bool(i%2)},'response':{'data':{'id':i,'tag':f'tag-{i%width:03d}','score':i%100},'ok':not(profile_id=='mixed_calls' and i%5==0)}} for i in range(count)]
    return Fixture([{'contracts':contracts,'calls':calls,'options':{'strict':True,'ignore_extra_response_fields':False}}],metadata={'profile_id':profile_id,'size':size})


class Checker(Checked):
    def check(self,index,source,result):
        self.accept(index,source,result);contracts={c['name']:c for c in source['contracts']};counts={name:[0,0] for name in contracts}
        equal(len(result['results']),len(source['calls']))
        for call,out in zip(source['calls'],result['results']):
            passed=call['response']['ok'];contained_report(out,{'label':call['label'],'contract':call['contract'],'valid':passed})
            if passed:equal(out['violations'],[])
            else:
                equal(len(out['violations']),1);contained_report(out['violations'][0],{'kind':'equals','path':'ok'});require(out['violations'][0]['message'].strip())
            counts[call['contract']][0 if passed else 1]+=1
        passed=sum(v[0] for v in counts.values());failed=sum(v[1] for v in counts.values())
        contained_report(result['summary'],{'contracts_checked':len(contracts),'calls_checked':len(source['calls']),'passed':passed,'failed':failed,
                         'by_contract':[{'name':name,'calls_checked':sum(counts[name]),'passed':counts[name][0],'failed':counts[name][1],'valid':counts[name][1]==0} for name in sorted(contracts)]})
        contained_report(result['contract_validation'],[{'name':c['name'],'valid':True,'errors':[]} for c in source['contracts']])


def checker(profile_id,size,directory,metadata):return Checker('P039',directory,metadata)
