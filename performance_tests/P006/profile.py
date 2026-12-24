"""Source-marked YAML oracle plus byte entropy and explicit rule protocol."""
import base64, hashlib, math, re
from collections import Counter
import yaml
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, contained_report

PROFILES=(
    Profile('yaml','Ten-thousand-line YAML with sparse secrets',(2500,5000,10000),default=True,unit='lines',metadata={'target_seconds':3,'sensitive_fraction':.01}),
    Profile('entropy_rules','Entropy/custom/built-in rules and allowlist',(2500,5000,10000),unit='lines',metadata={'target_seconds':None}),
    Profile('stress','Larger source-location scan',(20000,),kind='stress',unit='lines',metadata={'target_seconds':None,'stress':True}),
)
def _input(profile_id,size,seed):
    lines=[]
    for i in range(size):
        key='password' if i%100==0 else 'label';value='local-fixed-value' if key=='password' else 'ordinary'
        if profile_id=='entropy_rules':
            if i%20==1:value='AKIA'+'A'*16
            elif i%20==2:value='ghp_'+'B'*36
            elif i%20==3:value='abc.def.ghi'
            elif i%20==4:value=base64.b85encode(hashlib.sha256(f'{seed}:{i}'.encode()).digest()).decode()
            elif i%20==5:value='EXTRA-value'
            elif i%20==6:value='suppressed-value';key='token'
        lines.append(f'entry{i:06}: {{{key}: "{value}"}}')
    options={'entropy_threshold':4.5}
    if profile_id=='entropy_rules':options.update(custom_rules=[{'id':'extra','pattern':'^EXTRA-','risk':'low'}],allowlist={'exact_values':['suppressed-value']})
    return {'files':[{'id':'config.yaml','format':'yaml','content':'\n'.join(lines)+'\n'}],'options':options}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size,seed)
    return Fixture([inp],metadata={'lines':size,'bytes':len(inp['files'][0]['content'].encode()),'seed':seed})

PATTERNS={
 'aws_access_key':(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b','high'),
 'github_token':(r'\bgh[pousr]_[A-Za-z0-9]{36,255}\b|\bgithub_pat_[A-Za-z0-9_]{20,255}\b','high'),
 'slack_token':(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b','high'),
 'jwt':(r'(?<![A-Za-z0-9_.-])[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![A-Za-z0-9_.-])','medium'),
 'private_key':(r'-----BEGIN (?P<label>(?:(?:RSA|EC|DSA|OPENSSH|ENCRYPTED) )?PRIVATE KEY)-----\s*.+?\s*-----END (?P=label)-----','critical'),
}
def reference(inp):
    findings=[];options=inp['options'];allow=options.get('allowlist',{});threshold=options.get('entropy_threshold',4.5)
    rules=[(name,re.compile(pattern,re.S if name=='private_key' else 0),risk) for name,(pattern,risk) in PATTERNS.items()]
    rules += [(r['id'],re.compile(r['pattern']),r['risk']) for r in options.get('custom_rules',[])]
    def visit(node,path,leaf,file):
        if isinstance(node,yaml.MappingNode):
            for k,v in node.value:visit(v,k.value if not path else path+'.'+k.value,k.value,file)
        elif isinstance(node,yaml.SequenceNode):
            for j,v in enumerate(node.value):visit(v,f'{path}[{j}]',leaf,file)
        elif node.tag=='tag:yaml.org,2002:str':
            value=node.value.strip()
            if not value or value.casefold() in ('null','your-key-here','example','changeme') or re.fullmatch('x{3,}',value,re.I) or re.fullmatch(r'\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*\})',value):return
            if value in allow.get('exact_values',[]) or leaf in allow.get('keys',[]) or path in allow.get('keys',[]) or any(re.search(p,value) for p in allow.get('patterns',[])):return
            hits=[]
            if any(re.search(p,leaf,re.I) for p in ['password','token','secret','api_key','private_key','auth','credential']+options.get('key_rules',[])):hits.append(('key_name','high'))
            data=value.encode();counts=Counter(data);entropy=-sum((n/len(data))*math.log2(n/len(data)) for n in counts.values())
            if entropy>threshold:hits.append(('entropy','medium'))
            hits += [(name,risk) for name,p,risk in rules if p.search(value)]
            snippet='*'*len(value) if len(value)<=6 else value[:3]+'...'+value[-3:]
            for name,risk in hits:findings.append({'file':file,'line':node.start_mark.line+1,'column':node.start_mark.column+1,'key':path,'rule':name,'risk':risk,'snippet':snippet})
    for file in inp['files']:visit(yaml.compose(file['content']),'','',file['id'])
    findings.sort(key=lambda f:(f['file'],f['line'],f['column'],f['rule'],f['key']))
    return {'findings':findings,'summary':{'files':len(inp['files']),'findings':len(findings),'critical':sum(f['risk']=='critical' for f in findings),'high':sum(f['risk']=='high' for f in findings)}}

class Checker(BaseChecker):
    def check(self,index,input_data,result):contained_report(result,reference(input_data))
def checker(profile_id,size,directory,metadata):return Checker()
