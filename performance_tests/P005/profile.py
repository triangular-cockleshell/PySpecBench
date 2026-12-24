"""TOML/PEP parsing and semantic normalized-document round trips, outside timing."""
import json, math, tomllib
from packaging.requirements import Requirement, InvalidRequirement
from performance_tests.shared.profile import Profile, Fixture, BaseChecker, require, equal

PROFILES=(
    Profile('validation','Valid PEP-508 dependencies without normalization',(500,1000,2000),unit='dependencies',metadata={'target_seconds':2,'lines_at_max':1000}),
    Profile('normalized','Valid dependencies with semantic normalization',(500,1000,2000),default=True,unit='dependencies',metadata={'target_seconds':2,'lines_at_max':1000}),
    Profile('invalid','Independent invalid requirement reports',(500,1000,2000),unit='dependencies',metadata={'target_seconds':None,'invalid_fraction':.05}),
    Profile('stress','Larger normalization workload',(4000,),kind='stress',unit='dependencies',metadata={'target_seconds':None,'stress':True}),
)
def _input(profile_id,size):
    deps=[f'lib{i:06}[fast]>=1.0,<3; python_version >= "3.9"' if not(profile_id=='invalid' and i%20==0) else f'lib{i:06}>>!' for i in range(size)]
    lines=['[project]','name = "frozen-project"','version = "1.2.0"','requires-python = ">=3.9"','dependencies = [']
    for i in range(0,size,3):lines.append('  '+', '.join(json.dumps(x) for x in deps[i:i+3])+',')
    lines+= [']','[project.scripts]','app = "frozen.main:run"','[build-system]','requires = ["setuptools>=69"]','build-backend = "setuptools.build_meta"','[tool.freeze]','name = "保留未知值"','values = [3, 2, 1]']
    target=max(len(lines),size//2)
    lines+=['# deterministic padding']*(target-len(lines))
    return {'toml':'\n'.join(lines)+'\n','mode':'required','emit_normalized':profile_id!='validation'}

def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});inp=_input(profile_id,size)
    return Fixture([inp],metadata={'dependencies':size,'physical_lines':inp['toml'].count('\n'),'seed':seed})

def _violations(data):
    output=[]
    for i,value in enumerate(data['project']['dependencies']):
        try:Requirement(value)
        except InvalidRequirement:output.append({'path':f'project.dependencies[{i}]','code':'invalid_dependency','severity':'error'})
    return sorted(output,key=lambda e:(e['path'],e['code']))

def _normalized(data):
    """Small independent writer used only for trusted selftest fixtures, never subject code."""
    lines=[]
    def table(node,path):
        if path:lines.append('['+'.'.join(path)+']')
        for k in sorted(node):
            if type(node[k]) is not dict:lines.append(json.dumps(k,ensure_ascii=False)+' = '+json.dumps(node[k],ensure_ascii=False))
        for k in sorted(node):
            if type(node[k]) is dict:table(node[k],path+[k])
    table(data,[]);return '\n'.join(lines)+'\n'

def reference(inp):
    data=tomllib.loads(inp['toml']);vs=_violations(data)
    return {'valid':not vs,'violations':[dict(e,message='Invalid PEP-508 dependency') for e in vs],'normalized_toml':_normalized(data) if inp['emit_normalized'] else None}

def _toml_equal(actual,expected):
    if type(actual) is not type(expected):return False
    if type(expected) is dict:return actual.keys()==expected.keys() and all(_toml_equal(actual[k],expected[k]) for k in expected)
    if type(expected) is list:return len(actual)==len(expected) and all(_toml_equal(a,b) for a,b in zip(actual,expected))
    if type(expected) is float and math.isnan(expected):return math.isnan(actual)
    return actual==expected

class Checker(BaseChecker):
    def __init__(self):self.normalized=[];self.checked_verifications=0
    def check(self,index,input_data,result):
        source=tomllib.loads(input_data['toml']);vs=_violations(source)
        equal(result.get('valid'),not vs);require(type(result.get('violations')) is list and len(result['violations'])==len(vs))
        for got,want in zip(result['violations'],vs):
            for k,v in want.items():equal(got.get(k),v)
            require(type(got.get('message')) is str and bool(got['message'].strip()))
        if not input_data['emit_normalized']:equal(result.get('normalized_toml'),None);return
        norm=result.get('normalized_toml');require(type(norm) is str and norm.endswith('\n') and not norm.endswith('\n\n'))
        try:parsed=tomllib.loads(norm)
        except tomllib.TOMLDecodeError as error:raise AssertionError('normalized_toml is not parseable TOML') from error
        require(_toml_equal(parsed,source),'normalization changed TOML values or types')
        def ordered(node):
            # TOML parsing inserts scalars before child tables, so validate each domain independently.
            for nested in (False,True):equal([k for k in node if (type(node[k]) is dict)==nested],sorted(k for k in node if (type(node[k]) is dict)==nested),'normalized key/table ordering differs')
            for v in node.values():
                if type(v) is dict:ordered(v)
        ordered(parsed);self.normalized.append((norm,input_data))
    def verification_calls(self):
        return [{'toml':n,'mode':i['mode'],'emit_normalized':True} for n,i in self.normalized]
    def check_verification(self,index,input_data,result):
        equal(result.get('normalized_toml'),input_data['toml'],'own normalization is not idempotent')
        self.checked_verifications+=1
    def finish(self):require(self.checked_verifications==len(self.normalized),'normalization verification incomplete')

def checker(profile_id,size,directory,metadata):return Checker()
