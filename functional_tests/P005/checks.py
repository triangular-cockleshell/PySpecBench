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

import tomllib,re,keyword
from packaging.version import Version,InvalidVersion
from packaging.specifiers import SpecifierSet,InvalidSpecifier
from packaging.requirements import Requirement,InvalidRequirement
from functional_tests.shared.records import RequirementNotObserved
from collections import Counter

def entry_point_valid(value):
    if value.count(':')!=1:return False
    return all(part.isidentifier() and not keyword.iskeyword(part)
               for side in value.split(':') for part in side.split('.'))

def toml_equal(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is float and math.isnan(left) and math.isnan(right):
        return True
    if type(left) is dict:
        return left.keys() == right.keys() and all(toml_equal(left[k], right[k]) for k in left)
    if type(left) is list:
        return len(left) == len(right) and all(toml_equal(a, b) for a, b in zip(left, right))
    return left == right

def parsed_normalization(value):
    assert type(value) is str
    try:
        return tomllib.loads(value)
    except tomllib.TOMLDecodeError as error:
        raise AssertionError("normalized_toml is not valid TOML") from error

def document_reference(inp):
    try:data=tomllib.loads(inp['toml'])
    except tomllib.TOMLDecodeError:return None,[('', 'toml_syntax')]
    violations=[]
    def add(path,code):violations.append((path,code))
    def requires(values,path):
        if not isinstance(values,list):add(path,'invalid_type');return
        for i,v in enumerate(values):
            p=f'{path}[{i}]'
            if not isinstance(v,str):add(p,'invalid_type');continue
            try:Requirement(v)
            except InvalidRequirement:add(p,'invalid_dependency')
    if 'project' not in data:add('project','missing_field')
    elif not isinstance(data['project'],dict):add('project','invalid_type')
    else:
        p=data['project'];needed=['name','version']+(['requires-python','dependencies'] if inp.get('mode','required')=='required' else [])
        for k in needed:
            if k not in p:add('project.'+k,'missing_field')
        for k in ('name','version','requires-python'):
            if k not in p:continue
            value=p[k];path='project.'+k
            if not isinstance(value,str):add(path,'invalid_type');continue
            if k=='name':
                if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?',value):add(path,'invalid_name')
            elif k=='version':
                try:Version(value)
                except InvalidVersion:add(path,'invalid_version')
            else:
                try:SpecifierSet(value)
                except InvalidSpecifier:add(path,'invalid_specifier')
        if 'dependencies' in p:requires(p['dependencies'],'project.dependencies')
        for k in ('urls','scripts','gui-scripts'):
            if k not in p:continue
            if not isinstance(p[k],dict):add('project.'+k,'invalid_type');continue
            for name,value in p[k].items():
                path='project.'+k+'.'+name
                if not isinstance(value,str):add(path,'invalid_type')
                elif k!='urls' and not entry_point_valid(value):add(path,'invalid_entry_point')
    if 'build-system' in data:
        b=data['build-system']
        if not isinstance(b,dict):add('build-system','invalid_type')
        else:
            for k in ('requires','build-backend'):
                if k not in b:add('build-system.'+k,'missing_field')
            if 'requires' in b:requires(b['requires'],'build-system.requires')
            if 'build-backend' in b and not isinstance(b['build-backend'],str):add('build-system.build-backend','invalid_type')
    return data,sorted(set(violations))

def _complete_document(actual,input_data,workdir,args):
    data,violations=document_reference(input_data)
    assert [(v['path'],v['code']) for v in actual['violations']]==violations
    assert actual['valid']==(not violations)
    if data is not None and input_data.get('emit_normalized',False):
        norm=actual['normalized_toml'];assert isinstance(norm,str) and norm.endswith('\n') and not norm.endswith('\n\n')
        parsed=parsed_normalization(norm);assert toml_equal(parsed,data);normalized_order(parsed)
    else:assert actual['normalized_toml'] is None


def document(actual,input_data,workdir,args):
    fr=args.get('fr')
    if not fr:return _complete_document(actual,input_data,workdir,args)
    data,want=document_reference(input_data);got=[(v['path'],v['code']) for v in actual['violations']]
    if data is not None and ('', 'toml_syntax') in got and fr != 'FR-01':
        raise RequirementNotObserved('The subject reported a parse failure for a valid TOML fixture')
    selectors={
        'FR-02':lambda p,c:c=='missing_field' and p.startswith('project'),
        'FR-03':lambda p,c:(p in ('project.name','project.version','project.requires-python','project.dependencies') or p.startswith('project.dependencies[')) and c in ('invalid_type','invalid_name','invalid_specifier'),
        'FR-04':lambda p,c:p=='project.version' and c not in ('missing_field','invalid_type'),
        'FR-05':lambda p,c:p.startswith(('project.dependencies[','build-system.requires[')) and c!='invalid_type',
        'FR-06':lambda p,c:p.startswith(('project.urls','project.scripts','project.gui-scripts','build-system')) and not (p.startswith('build-system.requires[') and c=='invalid_dependency'),
    }
    if fr in selectors:
        select=selectors[fr]
        assert Counter(x for x in got if select(*x))==Counter(x for x in want if select(*x))
    elif fr in ('FR-01','FR-08'):
        assert got==want and actual['valid'] is (not want)
        if fr=='FR-01' and data is None:
            assert actual['normalized_toml'] is None
            assert actual['violations'][0]['severity']=='error'
    elif fr=='FR-07':
        assert Counter(x for x in got if x[1]=='missing_field')==Counter(x for x in want if x[1]=='missing_field')
        assert all(v['severity']=='error' for v in actual['violations'])
    if fr=='FR-09':
        if data is not None and input_data.get('emit_normalized',False):
            norm=actual['normalized_toml'];parsed=parsed_normalization(norm);assert toml_equal(parsed,data)
            assert norm.endswith('\n') and not norm.endswith('\n\n')
            normalized_order(parsed)
        else:assert actual['normalized_toml'] is None
    if fr=='FR-10':
        assert data is not None, 'Trusted unknown-field fixture must parse'
        unknown=unknown_values(data)
        assert unknown, 'FR-10 needs an actual unvalidated field'
        prefixes=['.'.join(path) for path in unknown]
        assert not any(any(p==prefix or p.startswith(prefix+'.') or p.startswith(prefix+'[')
                           for prefix in prefixes) for p,c in got)
        if input_data.get('emit_normalized',False):
            normalized=actual['normalized_toml']
            if normalized is None:
                raise RequirementNotObserved('Normalization was not returned, so unknown-field preservation is not observable')
            parsed=parsed_normalization(normalized)
            for path,value in unknown.items():
                cursor=parsed
                for part in path:
                    assert isinstance(cursor,dict) and part in cursor, ('Unknown field missing',path)
                    cursor=cursor[part]
                assert toml_equal(cursor,value), ('Unknown field changed',path)


def unknown_values(data):
    values={(key,):value for key,value in data.items() if key not in ('project','build-system')}
    recognized={'project':{'name','version','requires-python','dependencies','urls','scripts','gui-scripts'},
                'build-system':{'requires','build-backend'}}
    for table,fields in recognized.items():
        if isinstance(data.get(table),dict):
            values.update({(table,key):value for key,value in data[table].items() if key not in fields})
    return values


def normalized_order(data):
    if isinstance(data,dict):
        scalars=[k for k,v in data.items() if not isinstance(v,dict)]
        tables=[k for k,v in data.items() if isinstance(v,dict)]
        assert scalars==sorted(scalars) and tables==sorted(tables), 'Normalized keys/tables are not sorted'
        for value in data.values():normalized_order(value)
    elif isinstance(data,list):
        for value in data:normalized_order(value)
