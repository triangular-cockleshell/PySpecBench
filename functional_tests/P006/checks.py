"""Independent semantic checks for version 2.0; no generated code is imported."""
import math
from fractions import Fraction

def equivalent(actual, expected, tolerance=1e-9):
    if isinstance(expected,dict):
        assert isinstance(actual,dict) and set(expected)<=set(actual)
        for k,v in expected.items(): equivalent(actual[k],v,tolerance)
    elif isinstance(expected,list):
        assert isinstance(actual,list) and len(actual)==len(expected)
        for a,b in zip(actual,expected): equivalent(a,b,tolerance)
    elif type(expected) in (int,float):
        assert type(actual) in (int,float) and (type(actual) is int or math.isfinite(actual))
        assert type(expected) is int or math.isfinite(expected)
        assert abs(Fraction(actual)-Fraction(expected))<=Fraction(tolerance), (actual,expected)
    else: assert type(actual) is type(expected) and actual==expected, (actual,expected)

import json,re,tomllib,math
from collections import Counter
import yaml
from functional_tests.P006.toml_locations import string_locations

RULES={
'aws_access_key':('high',r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
'github_token':('high',r'\bgh[pousr]_[A-Za-z0-9]{36,255}\b|\bgithub_pat_[A-Za-z0-9_]{20,255}\b'),
'slack_token':('high',r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b'),
'jwt':('medium',r'(?<![A-Za-z0-9_.-])[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![A-Za-z0-9_.-])'),
'private_key':('critical',r'-----BEGIN ((?:(?:RSA|EC|DSA|OPENSSH|ENCRYPTED) )?PRIVATE KEY)-----[\s\S]+?-----END \1-----')}

def path_key(parent,key):
    part=key if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',key) else '['+json.dumps(key,ensure_ascii=False)+']'
    return part if not parent else parent+('.' if not part.startswith('[') else '')+part

def candidates(file):
    source=file['content'];fmt=file.get('format')
    if fmt is None:
        ext=file['id'].rsplit('.',1)[-1].lower();fmt={'yml':'yaml','yaml':'yaml','json':'json','toml':'toml'}.get(ext,'env')
    out=[]
    if not source:return out
    def add(key,leaf,value,line,column):
        if isinstance(value,str):out.append((key,leaf,value.strip(),line,column))
    if fmt=='env':
        for row,line in enumerate(source.splitlines(),1):
            if not line.strip() or line.lstrip().startswith('#'):continue
            m=re.fullmatch(r'\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)',line);assert m
            value=m[2];offset=m.start(2)
            if value[:1] in ('"',"'") and value[-1:]==value[:1]:value=value[1:-1];offset+=1
            add(m[1],m[1],value,row,offset+1)
    elif fmt=='yaml':
        node=yaml.compose(source)
        def visit(n,path='',leaf=''):
            if isinstance(n,yaml.ScalarNode):
                if n.tag=='tag:yaml.org,2002:str':
                    line=n.start_mark.line+1;column=n.start_mark.column+1
                    if n.style in ('|','>'):
                        for j,s in enumerate(source.splitlines()[n.start_mark.line+1:],n.start_mark.line+2):
                            if s.strip():line=j;column=len(s)-len(s.lstrip())+1;break
                    add(path or '$',leaf,n.value,line,column)
            elif isinstance(n,yaml.MappingNode):
                for k,v in n.value:visit(v,path_key(path,k.value),k.value)
            else:
                for i,v in enumerate(n.value):visit(v,f'{path}[{i}]',leaf)
        if node:visit(node)
    elif fmt=='json':
        decoder=json.JSONDecoder()
        def whitespace(i):
            while i<len(source) and source[i].isspace():i+=1
            return i
        def visit(i,path='',leaf=''):
            i=whitespace(i)
            if source[i]=='{':
                i=whitespace(i+1)
                while source[i]!='}':
                    k,end=decoder.raw_decode(source,i);i=whitespace(end);assert source[i]==':'
                    i=whitespace(visit(i+1,path_key(path,k),k))
                    if source[i]==',':i=whitespace(i+1)
                    else:break
                return i+1
            if source[i]=='[':
                i=whitespace(i+1);index=0
                while source[i]!=']':
                    i=whitespace(visit(i,f'{path}[{index}]',leaf));index+=1
                    if source[i]==',':i=whitespace(i+1)
                    else:break
                return i+1
            value,end=decoder.raw_decode(source,i);line=source.count('\n',0,i)+1;column=i-source.rfind('\n',0,i)
            add(path or '$',leaf,value,line,column);return end
        visit(0)
    else:
        data=tomllib.loads(source)
        locations=string_locations(source)
        def visit(v,path='',leaf='',parts=()):
            if isinstance(v,dict):
                for k,x in v.items():visit(x,path_key(path,k),k,parts+(k,))
            elif isinstance(v,list):
                for i,x in enumerate(v):visit(x,f'{path}[{i}]',leaf,parts+(i,))
            elif isinstance(v,str):
                assert parts in locations, 'Validated TOML string path has no source position'
                line,column=locations[parts];add(path,leaf,v,line,column)
        visit(data)
    return out

def scan_reference(inp):
    options=inp.get('options',{});allow=options.get('allowlist',{});findings=[]
    keyrules=['password','token','secret','api_key','private_key','auth','credential']+options.get('key_rules',[])
    rules=dict(RULES);rules.update({r['id']:(r['risk'],r['pattern']) for r in options.get('custom_rules',[])})
    for file in inp['files']:
        for key,leaf,value,line,column in candidates(file):
            if not value or value.casefold() in {'null','your-key-here','example','changeme'} or re.fullmatch('x{3,}',value,re.I) or re.fullmatch(r'\$(?:[A-Za-z_][A-Za-z0-9_]*|\{[A-Za-z_][A-Za-z0-9_]*\})',value):continue
            if value in allow.get('exact_values',[]) or leaf in allow.get('keys',[]) or key in allow.get('keys',[]) or any(re.search(p,value) for p in allow.get('patterns',[])):continue
            matched={}
            if any(re.search(p,leaf,re.I) for p in keyrules):matched['key_name']='high'
            data=value.encode('utf-8');entropy=-sum((n/len(data))*math.log2(n/len(data)) for n in Counter(data).values())
            if entropy>options.get('entropy_threshold',4.5):matched['entropy']='medium'
            for name,(risk,pattern) in rules.items():
                if re.search(pattern,value):matched[name]=risk
            snippet='*'*len(value) if len(value)<=6 else value[:3]+'...'+value[-3:]
            for rule,risk in matched.items():findings.append({'file':file['id'],'line':line,'column':column,'key':key,'rule':rule,'risk':risk,'snippet':snippet})
    findings.sort(key=lambda f:(f['file'],f['line'],f['column'],f['rule'],f['key']))
    return {'findings':findings,'summary':{'files':len(inp['files']),'findings':len(findings),'critical':sum(f['risk']=='critical' for f in findings),'high':sum(f['risk']=='high' for f in findings)}}

def _complete_secrets(actual,input_data,workdir,args):equivalent(actual,scan_reference(input_data),0)


def secrets(actual,input_data,workdir,args):
    from functional_tests.shared.records import RequirementNotObserved
    fr=args.get('fr')
    if not fr:return _complete_secrets(actual,input_data,workdir,args)
    want=scan_reference(input_data)
    identity=lambda f:(f['file'],f['key'],f['rule'])
    if fr in ('FR-02','FR-03','FR-04','FR-05'):
        rules={'FR-02':{'key_name'},'FR-03':{'entropy'},'FR-04':set(RULES),'FR-05':{r['id'] for r in input_data.get('options',{}).get('custom_rules',[])}}[fr]
        # Detection is a multiset; sorting and source coordinates have their own FRs.
        project=lambda out:Counter(identity(f)+(f['risk'],) for f in out['findings'] if f['rule'] in rules)
        assert project(actual)==project(want)
    if fr=='FR-01':
        # Mandatory key-name controls reveal decoded file/key traversal only.
        assert {(f['file'],f['key']) for f in actual['findings']}=={(f['file'],f['key']) for f in want['findings']}
    if fr in ('FR-06','FR-07','FR-09'):
        assert Counter(identity(f) for f in actual['findings'])==Counter(identity(f) for f in want['findings'])
    if fr=='FR-08':
        expected={identity(f):f for f in want['findings']}
        for finding in actual['findings']:
            assert identity(finding) in expected, 'Finding identifies no expected source/rule'
            equivalent(finding,expected[identity(finding)],0)
        if Counter(identity(f) for f in actual['findings'])!=Counter(identity(f) for f in want['findings']):
            raise RequirementNotObserved('A detected finding is absent or duplicated; its report fields cannot all be observed')
    if fr=='FR-10':
        # Counts describe emitted findings, independent of which detection rule failed.
        emitted=actual['findings']
        expected={'files':len(input_data['files']),'findings':len(emitted),
                  'critical':sum(f['risk']=='critical' for f in emitted),
                  'high':sum(f['risk']=='high' for f in emitted)}
        equivalent(actual['summary'],expected,0)
        assert emitted==sorted(emitted,key=lambda f:(f['file'],f['line'],f['column'],f['rule'],f['key']))
        if want['findings'] and not emitted:
            raise RequirementNotObserved('No findings were emitted; required finding ordering is not observable')

def toml_source_positions(actual,input_data,workdir,args):
    """Directly scored hand-positioned TOML fixtures, without broad FR attribution."""
    return secrets(actual,input_data,workdir,{'fr':'FR-08'})
