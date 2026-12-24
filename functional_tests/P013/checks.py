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

import hashlib,json,datetime,re
from decimal import Decimal
import yaml
from collections import defaultdict
from functional_tests.shared.records import RequirementNotObserved

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')

def typed_equal(a,b):
    if type(a) is bool or type(b) is bool:return type(a) is type(b) and a==b
    if isinstance(a,dict) and isinstance(b,dict):return set(a)==set(b) and all(typed_equal(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(typed_equal(x,y) for x,y in zip(a,b))
    return a==b and (type(a) is type(b) or type(a) in (int,float) and type(b) in (int,float))

def condition_date(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
        raise ValueError('in_date_range requires YYYY-MM-DD strings')
    try:return datetime.date.fromisoformat(value)
    except ValueError as error:raise ValueError('in_date_range requires a valid calendar date') from error

def condition_schema(node):
    if isinstance(node,list):
        for child in node:condition_schema(child)
        return
    if not isinstance(node,dict):raise ValueError('Condition must be a node or a list')
    if set(node) in ({'and'},{'or'}):
        children=node[next(iter(node))]
        if not isinstance(children,list):raise ValueError('Condition group must contain a list')
        for child in children:condition_schema(child)
        return
    if set(node)!={'attr','op','value'} or not isinstance(node['attr'],str) or not node['attr']:
        raise ValueError('Condition leaf requires attr, op and value')
    op=node['op'];value=node['value']
    if op not in ('eq','ne','lt','le','gt','ge','contains','in_date_range'):
        raise ValueError('Unknown condition operator')
    if op in ('lt','le','gt','ge') and (type(value) not in (int,float) or (type(value) is float and not math.isfinite(value))):
        raise ValueError('Numeric rule value must be finite and exclude booleans')
    if op=='contains' and not isinstance(value,str):raise ValueError('contains rule value must be a string')
    if op=='in_date_range':
        if not isinstance(value,list) or len(value)!=2:raise ValueError('Date range must have two dates')
        if condition_date(value[0])>condition_date(value[1]):raise ValueError('Date range is reversed')

def condition(node,ctx):
    if isinstance(node,list):return all(condition(n,ctx) for n in node)
    if 'and' in node:return all(condition(n,ctx) for n in node['and'])
    if 'or' in node:return any(condition(n,ctx) for n in node['or'])
    if node['attr'] not in ctx:return False
    a=ctx[node['attr']]; b=node['value'];op=node['op']
    if op=='eq':return typed_equal(a,b)
    if op=='ne':return not typed_equal(a,b)
    if op=='contains':
        if not isinstance(a,str) or not isinstance(b,str):raise ValueError('contains requires two strings')
        return b in a
    if op=='in_date_range':return condition_date(b[0])<=condition_date(a)<=condition_date(b[1])
    if type(a) not in (int,float) or type(b) not in (int,float) or (type(a) is float and not math.isfinite(a)) or (type(b) is float and not math.isfinite(b)):
        raise ValueError('Numeric condition requires two finite numbers excluding booleans')
    return {'lt':lambda:a<b,'le':lambda:a<=b,'gt':lambda:a>b,'ge':lambda:a>=b}[op]()

def flags_reference(inp):
    definitions=inp['definitions'];definitions=yaml.safe_load(definitions) if isinstance(definitions,str) else definitions
    for definition in definitions.values():
        for rule in definition.get('rules',[]):condition_schema(rule.get('conditions',[]))
    ev=[];audit=[]
    for i,ctx in enumerate(inp['contexts']):
        for name in inp.get('requested_flags',sorted(definitions)):
            rule_id=None
            if name not in definitions:value=inp.get('fallback',False)
            else:
                d=definitions[name];rules=d.get('rules',[])
                value=d['enabled'] if not rules else False if not d['enabled'] else d['default']
                if rules and d['enabled']:
                    for rule in rules:
                        if not condition(rule.get('conditions',[]),ctx):continue
                        if 'rollout_percentage' in rule:
                            key=rule.get('key_attribute','user_id')
                            if key not in ctx:continue
                            h=int.from_bytes(hashlib.sha256(canonical([name,ctx[key]])).digest()[:8],'big')
                            if h*100>=Fraction(Decimal(json.dumps(rule['rollout_percentage'])))*(2**64):continue
                        value=rule['value'];rule_id=rule['id'];break
            row={'context_index':i,'flag':name,'value':value,'matched_rule':rule_id};ev.append(row)
            if inp.get('emit_audit',True):audit.append({**row,'context_hash':hashlib.sha256(canonical(ctx)).hexdigest()})
    return {'evaluations':ev,'audit':audit}

def _complete_flags(actual,input_data,workdir,args):equivalent(actual,flags_reference(input_data),0)


def flags(actual,input_data,workdir,args):
    fr=args.get('fr')
    if not fr:return _complete_flags(actual,input_data,workdir,args)
    want=flags_reference(input_data)
    if fr=='FR-09':
        equivalent(actual['evaluations'],want['evaluations'],0)
        equivalent(actual['audit'],want['audit'],0)
        return
    definitions=input_data['definitions']
    if isinstance(definitions,str):definitions=yaml.safe_load(definitions)
    rows=defaultdict(list)
    for row in actual['evaluations']:
        rows[(row['context_index'],row['flag'])].append(row)
    occurrences=defaultdict(int)
    selected=0
    for expected in want['evaluations']:
        key=(expected['context_index'],expected['flag'])
        occurrence=occurrences[key];occurrences[key]+=1
        definition=definitions.get(expected['flag'])
        static=definition is not None and (not definition.get('rules',[]) or not definition['enabled'])
        conditional=definition is not None and bool(definition.get('rules',[])) and definition['enabled']
        relevant=(fr=='FR-03' and static or
                  fr in ('FR-04','FR-05','FR-06','FR-07') and conditional or
                  fr=='FR-08' and (definition is None or conditional and expected['matched_rule'] is None))
        if not relevant:continue
        selected+=1
        if len(rows[key])<=occurrence:
            raise RequirementNotObserved('The required context/flag evaluation is missing')
        observed=rows[key][occurrence]
        if fr in ('FR-03','FR-04'):
            assert observed['matched_rule']==expected['matched_rule']
            assert observed['value'] is expected['value']
        elif fr in ('FR-05','FR-06','FR-07'):
            # matched_rule directly exposes predicate/group/gate decisions;
            # an unrelated wrong default value belongs to FR-08.
            assert observed['matched_rule']==expected['matched_rule']
        elif fr=='FR-08':
            if observed['matched_rule'] is not None:
                raise RequirementNotObserved('A selected rule prevents observation of the default/fallback branch')
            assert observed['value'] is expected['value']
    assert selected, 'Trusted fixture has no behavior for the requested FR'


def output_projection(output):
    """Only contract fields participate in representation-equivalence tests."""
    fields=('context_index','flag','value','matched_rule')
    return {key:[{field:row[field] for field in fields+(('context_hash',) if key=='audit' else ())}
                 for row in output[key]] for key in ('evaluations','audit')}
