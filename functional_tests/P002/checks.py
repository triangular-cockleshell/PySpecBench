"""Independent semantic checks for version 2.0; no generated code is imported."""
import math
from functional_tests.shared.jsonutil import json_equal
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

import csv,io,re,json,datetime

def text(v):
    if isinstance(v,str):return v
    return json.dumps(v,ensure_ascii=False,separators=(',',':'),allow_nan=False)

def coerce(raw,kind,fmt='%Y-%m-%d'):
    if kind=='string':return raw
    if kind=='int':
        if not re.fullmatch(r'[+-]?[0-9]+',raw):raise ValueError
        return int(raw)
    if kind=='float':
        if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?',raw):raise ValueError
        value=float(raw)
        if not math.isfinite(value):raise ValueError
        return value
    if kind=='bool':
        if raw.casefold() not in ('true','false','1','0','yes','no'):raise ValueError
        return raw.casefold() in ('true','1','yes')
    return datetime.datetime.strptime(raw,fmt).date().isoformat()

def equal(a,b):
    if type(a) is bool or type(b) is bool:return type(a) is type(b) and a==b
    return a==b

def csv_reference(inp):
    schema=inp['schema'];transforms=inp.get('transforms',[]);columns=[s['name'] for s in schema]
    provenance={s['name']:{s['name']} for s in schema};eligible={s['name']:s['name'] for s in schema};defaults={}
    for tr in transforms:
        kind=tr['type'];col=tr['column']
        if kind=='default' and eligible.get(col) is not None:defaults.setdefault(eligible[col],tr['value'])
        if kind=='rename':
            target=tr['to'];columns[columns.index(col)]=target;provenance[target]=provenance.pop(col);eligible[target]=eligible.pop(col)
        elif kind=='cast':eligible[col]=None
        elif kind=='derive':
            a,b=tr['from'];pos=min(columns.index(a),columns.index(b));sources=provenance[a]|provenance[b]
            columns=[n for n in columns if n not in (a,b)];columns.insert(pos,col)
            for n in (a,b):provenance.pop(n,None);eligible.pop(n,None)
            provenance[col]=sources;eligible[col]=None
    # Match csv.reader physical LF/CRLF lines; Unicode separators are field content.
    lines=list(io.StringIO(inp['csv']));reader=csv.reader(io.StringIO(inp['csv']),strict=True)
    records=[];last=0
    try:
        for record in reader:
            raw=''.join(lines[last:reader.line_num]);last=reader.line_num
            blank=raw.strip(' \t\r\n')==''
            records.append((record,blank))
    except csv.Error as error:
        raise ValueError('Malformed CSV quoting') from error
    while records and records[0][1]:records.pop(0)
    errors=[];rows=[]
    if not records:return {'columns':columns,'rows':[],'errors':[]}
    header=[s.strip() for s in records.pop(0)[0]];header[0]=header[0].lstrip('\ufeff').strip()
    if len(header)!=len(set(header)):raise ValueError('Duplicate header column name')
    missing=[s['name'] for s in schema if s.get('required',False) and s['name'] not in header]
    if missing:raise ValueError('Header missing required columns: '+', '.join(missing))
    source_positions={name:header.index(name)+1 for name in header}
    declared={s['name']:s for s in schema}
    def err(row,col,name,code):errors.append({'row':row,'column':col,'name':name,'code':code})
    if not inp.get('allow_extra_columns',False):
        for col,name in enumerate(header,1):
            if name not in declared:err(0,col,name,'extra_column')
    for number,(record,blank) in enumerate(records,1):
        if blank:continue
        if len(record)!=len(header):err(number,0,None,'row_length');continue
        values={};before=len(errors)
        for spec in sorted(schema,key=lambda s:source_positions.get(s['name'],len(header)+1)):
            name=spec['name'];pos=source_positions.get(name,0);raw=record[pos-1].strip() if pos else '';kind=spec['type'];value=None;converted=False
            if not raw:
                if spec.get('required',False):err(number,pos,name,'required')
                elif name in defaults:value=defaults[name];converted=True
            else:
                try:value=coerce(raw,kind,spec.get('format','%Y-%m-%d'));converted=True
                except (ValueError,OverflowError):err(number,pos,name,'cast_failed')
            if converted:
                for key in ('min','max'):
                    if key in spec and type(value) in (int,float) and (value<spec[key] if key=='min' else value>spec[key]):err(number,pos,name,key)
            if raw:
                for key in ('min_length','max_length'):
                    if key in spec and (len(raw)<spec[key] if key=='min_length' else len(raw)>spec[key]):err(number,pos,name,key)
                if 'pattern' in spec and re.search(spec['pattern'],raw) is None:err(number,pos,name,'pattern')
            if converted and 'allowed_values' in spec and not any(equal(value,v) for v in spec['allowed_values']):err(number,pos,name,'allowed_values')
            values[name]=value
        if len(errors)!=before:continue
        names=[s['name'] for s in schema];prov={n:{n} for n in names}
        for tr in transforms:
            kind=tr['type'];col=tr['column']
            if kind=='rename':
                target=tr['to'];values[target]=values.pop(col);names[names.index(col)]=target;prov[target]=prov.pop(col)
            elif kind=='default':
                if values[col] is None:values[col]=tr['value']
            elif kind=='cast' and values[col] is not None:
                try:values[col]=coerce(text(values[col]),tr['to'])
                except (ValueError,OverflowError):err(number,min((source_positions[n] for n in prov[col] if n in source_positions),default=0),col,'cast_failed')
            elif kind=='derive':
                a,b=tr['from'];pos=min(names.index(a),names.index(b));v=None if values[a] is None or values[b] is None else text(values[a])+tr.get('separator','')+text(values[b]);src=prov[a]|prov[b]
                for n in (a,b):values.pop(n);prov.pop(n)
                names=[n for n in names if n not in (a,b)];names.insert(pos,col);values[col]=v;prov[col]=src
        if len(errors)==before:rows.append({n:values[n] for n in names})
    return {'columns':columns,'rows':rows,'errors':errors}

def _complete_csv_rows(actual,input_data,workdir,args):
    expected=csv_reference(input_data);equivalent(actual['columns'],expected['columns'],0);assert json_equal(actual['rows'],expected['rows'])
    assert len(actual['errors'])==len(expected['errors'])
    for a,b in zip(actual['errors'],expected['errors']):equivalent(a,b,0);assert a['message'].strip()


def csv_rows(actual,input_data,workdir,args):
    """Score the declared behavior, leaving unrelated report fields to API checks."""
    from collections import Counter
    from functional_tests.shared.jsonutil import json_equal
    fr=args.get('fr')
    if not fr:return _complete_csv_rows(actual,input_data,workdir,args)
    expected=csv_reference(input_data)
    if fr=='FR-01':
        # CSV record parsing is observable through string cells and record count,
        # independently of numeric conversion and diagnostic formatting.
        assert len(actual['rows'])==len(expected['rows'])
        string_columns={s['name'] for s in input_data['schema'] if s['type']=='string'}
        for got,want in zip(actual['rows'],expected['rows']):
            for name in string_columns & set(want):
                assert name in got and json_equal(got[name],want[name])
    # FR-03 expressly excludes any row with a cell validation/conversion error;
    # retaining a constraint-invalid row is therefore a direct FR-03 violation.
    if fr in ('FR-03','FR-05','FR-08','FR-09'):
        equivalent(actual['rows'],expected['rows'],0)
    if fr in ('FR-02','FR-05','FR-08','FR-09'):
        equivalent(actual['columns'],expected['columns'],0)
    if fr=='FR-02':
        project=lambda errors:Counter(e['name'] for e in errors if e['code']=='extra_column')
        assert project(actual['errors'])==project(expected['errors'])
        assert all(set(row)<=set(expected['columns']) for row in actual['rows'])
        if expected['rows'] and not actual['rows']:
            from functional_tests.shared.records import RequirementNotObserved
            raise RequirementNotObserved('No rows were returned; dropping extra source columns is not observable')
    if fr=='FR-03':
        assert sum(e['code']=='cast_failed' for e in actual['errors'])==sum(e['code']=='cast_failed' for e in expected['errors'])
    if fr=='FR-04':
        codes={'required','min','max','min_length','max_length','pattern','allowed_values'}
        project=lambda errors:Counter(e['code'] for e in errors if e['code'] in codes)
        assert project(actual['errors'])==project(expected['errors'])
    if fr=='FR-06':
        want=[e['row'] for e in expected['errors'] if e['code']=='row_length']
        got=[e['row'] for e in actual['errors'] if e['code']=='row_length']
        assert got==want
        assert not any(e['row'] in want and e['code']!='row_length' for e in actual['errors'])
        assert len(actual['rows'])==len(expected['rows'])
    if fr=='FR-07':
        equivalent(actual['errors'],expected['errors'],0)
        assert all(e['message'].strip() for e in actual['errors'])
    if fr=='FR-08':assert json_equal(actual['rows'],expected['rows'])
    if fr=='FR-09':equivalent(actual['errors'],expected['errors'],0)
