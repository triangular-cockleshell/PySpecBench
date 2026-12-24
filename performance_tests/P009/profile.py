"""Template parse-heavy and loop-heavy shapes with analytically constructed complete output."""
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal

PROFILES=(
    Profile('tags','Ten complete source tags per line',(2500,5000,10000),default=True,unit='source lines',metadata={'target_seconds':5,'source_tags_per_line':10,'cache_policy':'whole solve; process warm-up controlled by runner'}),
    Profile('loops','Small template with large list-loop output',(25000,50000,100000),unit='iterations',metadata={'target_seconds':None,'source_tags':7}),
    Profile('nested','Scoped nested-loop metadata restoration',(125,250,500),unit='outer iterations',metadata={'target_seconds':None}),
    Profile('stress','Large source-tag and output shape',(20000,),kind='stress',unit='source lines',metadata={'target_seconds':None,'stress':True}),
)
LINE='中文{{ name | upper }}|{{ missing | default("ok") }}|{{ words | join(",") }}|{{ unsafe | escape }}|{{ words | length }}|{{ zero | default(9) }}{% if enabled %}YES{% else %}NO{% endif %}{# removed #}\n'
LINE_OUTPUT='中文ADA|ok|a,β|&lt;&amp;&quot;&#x27;|2|0YES\n'
def _input(profile_id,size):
    if profile_id in ('tags','stress'):
        return {'template':LINE*size,'data':{'name':'ada','words':['a','β'],'unsafe':'<&"\'','zero':0,'enabled':True},'options':{'undefined':'strict'}}
    if profile_id=='loops':
        return {'template':'{% for item in items %}{{ loop.index }}:{{ item | upper }}{% if loop.last %}!{% else %},{% endif %}{% endfor %}\n','data':{'items':[f'v{i}' for i in range(size)]}}
    if profile_id=='nested':
        return {'template':'{% for row in rows %}{{ loop.index }}[{% for item in row %}{{ loop.index }}:{{ item }},{% endfor %}]{{ loop.index }};{% endfor %}{{ item }}','data':{'rows':[[f'{i}-{j}' for j in range(8)] for i in range(size)],'item':'outer'}}
    raise ValueError(profile_id)

def build(profile_id,size,directory,seed):
    inp=_input(profile_id,size);return Fixture([inp],metadata={'template_bytes':len(inp['template'].encode()),'seed':seed})

def reference(inp):
    data=inp['data']
    if 'name' in data:rendered=LINE_OUTPUT*(inp['template'].count('{# removed #}'))
    elif 'items' in data:rendered=','.join(f'{i+1}:{v.upper()}' for i,v in enumerate(data['items']))+'!\n'
    else:rendered=''.join(str(i+1)+'['+''.join(f'{j+1}:{v},' for j,v in enumerate(row))+']'+str(i+1)+';' for i,row in enumerate(data['rows']))+'outer'
    return {'rendered':rendered,'warnings':[],'errors':[]}

class Checker(BaseChecker):
    def check(self,index,input_data,result):
        for key,value in reference(input_data).items():equal(result.get(key),value,'template '+key+' differs')
def checker(profile_id,size,directory,metadata):return Checker()
