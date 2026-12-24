"""Complete feature evaluations and SHA-256 wire-level rollout/audit oracle."""
import hashlib,json
from decimal import Decimal
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, contained_report

PROFILES=(
    Profile('sparse','100 definitions, ten requested flags, no audit',(25000,50000,100000),default=True,unit='contexts',metadata={'target_seconds':10,'definitions':100,'requested_flags':10,'rules_per_flag':3,'emit_audit':False}),
    Profile('audit','Same ten requests with full context audit',(50000,100000,200000),unit='contexts',metadata={'target_seconds':None,'definitions':100,'requested_flags':10,'rules_per_flag':3,'emit_audit':True}),
    Profile('dense','All 100 defined flags requested',(10000,25000,50000),unit='contexts',metadata={'target_seconds':None,'definitions':100,'requested_flags':100,'emit_audit':False}),
    Profile('stress','All 100 flags with mandatory audit output',(200000,),kind='stress',unit='contexts',metadata={'target_seconds':None,'stress':True,'definitions':100,'requested_flags':100,'emit_audit':True,'estimated_evaluations':20000000}),
)
def _input(profile_id,size,seed):
    definitions={}
    for j in range(100):
        definitions[f'f{j:03}']={'enabled':True,'default':False,'rules':[
            {'id':'tier','conditions':{'and':[{'attr':'tier','op':'eq','value':'premium'},{'attr':'age','op':'ge','value':21}]},'value':True},
            {'id':'launch','conditions':[{'attr':'env','op':'eq','value':'prod'},{'attr':'day','op':'in_date_range','value':['2024-01-01','2024-12-31']},{'attr':'text','op':'contains','value':'β'}],'rollout_percentage':37.5,'key_attribute':'user_id','value':True},
            {'id':'blocked','conditions':{'attr':'age','op':'lt','value':18},'value':False},
        ]}
    contexts=[{'user_id':f'u{seed}:{i}','age':i%60,'tier':'premium' if i%7==0 else 'basic','env':'prod' if i%3 else 'dev','day':'2024-06-01' if i%11 else '2025-01-01','text':'αβ' if i%5 else 'plain'} for i in range(size)]
    return {'definitions':definitions,'contexts':contexts,'requested_flags':sorted(definitions) if profile_id in ('dense','stress') else sorted(definitions)[:10],'emit_audit':profile_id in ('audit','stress'),'fallback':False}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});return Fixture([_input(profile_id,size,seed)],metadata={'contexts':size,'definitions':100,'requests_per_context':100 if profile_id in ('dense','stress') else 10,'seed':seed})

def _canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def rows(inp):
    for i,context in enumerate(inp['contexts']):
        for flag in inp['requested_flags']:
            matched=None;value=False
            if context['tier']=='premium' and context['age']>=21:matched='tier';value=True
            elif context['env']=='prod' and '2024-01-01'<=context['day']<='2024-12-31' and 'β' in context['text']:
                h=int.from_bytes(hashlib.sha256(_canonical([flag,context['user_id']])).digest()[:8],'big')
                if h*100<Decimal('37.5')*2**64:matched='launch';value=True
            if matched is None and context['age']<18:matched='blocked';value=False
            yield {'context_index':i,'flag':flag,'value':value,'matched_rule':matched}

def reference(inp):
    evaluations=list(rows(inp));audit=[]
    if inp['emit_audit']:
        hashes=[hashlib.sha256(_canonical(c)).hexdigest() for c in inp['contexts']]
        audit=[dict(row,context_hash=hashes[row['context_index']]) for row in evaluations]
    return {'evaluations':evaluations,'audit':audit}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        require(type(result) is dict);evaluations=result.get('evaluations');audit=result.get('audit');count=len(input_data['contexts'])*len(input_data['requested_flags'])
        require(type(evaluations) is list and len(evaluations)==count);require(type(audit) is list and len(audit)==(count if input_data['emit_audit'] else 0))
        current=-1;digest=None
        for k,row in enumerate(rows(input_data)):
            contained_report(evaluations[k],row)
            if input_data['emit_audit']:
                if row['context_index']!=current:current=row['context_index'];digest=hashlib.sha256(_canonical(input_data['contexts'][current])).hexdigest()
                contained_report(audit[k],dict(row,context_hash=digest))

def checker(profile_id,size,directory,metadata):return Checker()
