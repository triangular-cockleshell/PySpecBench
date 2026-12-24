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

import base64,hashlib,datetime
from functional_tests.shared.jsonutil import assert_matches, json_equal

def archive_bytes(value):
    try:
        return base64.b64decode(value,validate=True)
    except (ValueError,TypeError) as error:
        raise AssertionError("Returned archive is not strict base64") from error

def key(content):return hashlib.sha256(content.encode('utf-8')).hexdigest()

def instant(text):
    d=datetime.datetime.fromisoformat(text.replace('Z','+00:00'))
    return d.replace(tzinfo=datetime.timezone.utc) if d.tzinfo is None else d.astimezone(datetime.timezone.utc)

def _complete_archive(actual,input_data,workdir,args):
    binary=archive_bytes(actual['archive']);stats=actual['stats']
    assert stats['compressed_bytes']==len(binary)
    assert json_equal(stats['ratio'],len(binary)/stats['uncompressed_bytes'] if stats['uncompressed_bytes'] else 0)
    expected_mode='merge' if input_data.get('archive') or input_data.get('archives') else 'ingest' if input_data.get('records') else 'empty'
    assert stats['mode']==expected_mode
    for entry in actual['lookup']:
        if entry['content'] is not None:assert key(entry['content'])==entry['key']
    records=args.get('records')
    if records is None and expected_mode!='merge':records=input_data.get('records',[])
    if records is None:return
    logical={};ordered=[]
    for record in records:
        if record['id'] in logical:
            old=logical[record['id']];assert old['content']==record['content'] and instant(old['timestamp'])==instant(record['timestamp'])
        else:logical[record['id']]=record;ordered.append(record)
    unique=list(dict.fromkeys(key(r['content']) for r in ordered))
    assert [e['key'] for e in actual['index']['keys']]==unique
    assert stats['seen']==len(ordered) and stats['unique']==len(unique) and stats['duplicates']==len(ordered)-len(unique)
    assert stats['uncompressed_bytes']==sum(len(r['content'].encode('utf-8')) for r in ordered)
    contents={key(r['content']):r['content'] for r in ordered}
    assert_matches(actual['lookup'],[{'key':k,'content':contents.get(k)} for k in input_data.get('queries',{}).get('lookup',[])])
    range_query=input_data.get('queries',{}).get('range')
    expected=[] if range_query is None else [r['id'] for _,r in sorted(enumerate(ordered),key=lambda x:(instant(x[1]['timestamp']),x[0])) if instant(range_query['start'])<=instant(r['timestamp'])<=instant(range_query['end'])]
    assert actual['range']==expected
    if not ordered:assert stats['chunks']==0
    if len(unique)==1 and contents[unique[0]]:assert stats['chunks']==1 and actual['index']['keys'][0]['offset']==0


def archive(actual,input_data,workdir,args):
    fr=args.get('fr')
    if not fr:return _complete_archive(actual,input_data,workdir,args)
    stats=actual['stats']
    binary=archive_bytes(actual['archive']) if fr in ('FR-03','FR-07','FR-08') else None
    mode='merge' if input_data.get('archive') or input_data.get('archives') else 'ingest' if input_data.get('records') else 'empty'
    if fr=='FR-07':
        assert actual['verified'] is True
        for entry in actual['lookup']:
            if entry['content'] is not None:assert key(entry['content'])==entry['key']
    if fr=='FR-08':
        assert stats['compressed_bytes']==len(binary) and stats['mode']==mode
        assert json_equal(stats['ratio'],len(binary)/stats['uncompressed_bytes'] if stats['uncompressed_bytes'] else 0)
    records=args.get('records',input_data.get('records',[]) if mode!='merge' else None)
    if records is None:return
    logical={};ordered=[]
    for r in records:
        if r['id'] not in logical:logical[r['id']]=r;ordered.append(r)
        else:assert logical[r['id']]['content']==r['content'] and instant(logical[r['id']]['timestamp'])==instant(r['timestamp'])
    unique=list(dict.fromkeys(key(r['content']) for r in ordered));contents={key(r['content']):r['content'] for r in ordered}
    if fr=='FR-01':
        assert [e['key'] for e in actual['index']['keys']]==unique
        # FR-01 explicitly counts distinct logical records sharing content.
        # Query results and the remaining statistics have their own FR checks.
        assert stats['duplicates']==len(ordered)-len(unique)
    if fr=='FR-08':
        assert stats['seen']==len(ordered) and stats['unique']==len(unique) and stats['duplicates']==len(ordered)-len(unique)
    if fr=='FR-08':assert stats['uncompressed_bytes']==sum(len(r['content'].encode('utf-8')) for r in ordered)
    if fr in ('FR-04','FR-09'):assert [e['key'] for e in actual['index']['keys']]==unique
    if fr in ('FR-04','FR-06'):
        assert_matches(actual['lookup'],[{'key':k,'content':contents.get(k)} for k in input_data.get('queries',{}).get('lookup',[])])
    if fr=='FR-04':
        for e in actual['index']['keys']:assert 0<=e['chunk']<stats['chunks'] and e['offset']>=0
    if fr in ('FR-05','FR-06','FR-09'):
        query=input_data.get('queries',{}).get('range')
        want=[] if query is None else [r['id'] for _,r in sorted(enumerate(ordered),key=lambda x:(instant(x[1]['timestamp']),x[0])) if instant(query['start'])<=instant(r['timestamp'])<=instant(query['end'])]
        assert actual['range']==want
    if fr=='FR-03':
        if not ordered:assert stats['chunks']==0
        if len(unique)==1 and contents[unique[0]]:assert stats['chunks']==1 and actual['index']['keys'][0]['offset']==0
