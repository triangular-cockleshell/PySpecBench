"""Structural output contract for the revised task (independent of generated code)."""
import math

def _json(v):
    if v is None or isinstance(v, (str, bool)): return
    if type(v) is int:
        return  # Every Python integer is finite; do not convert it to float.
    if type(v) is float:
        assert math.isfinite(v)
        return
    if isinstance(v, list):
        for x in v: _json(x)
        return
    assert isinstance(v, dict) and all(isinstance(k, str) for k in v)
    for x in v.values(): _json(x)

def _fields(v, names):
    assert isinstance(v, dict)
    assert set(names) <= set(v), (set(names) - set(v))

def _num(v, minimum=0, integer=False):
    assert type(v) in ((int,) if integer else (int, float))
    assert (type(v) is int or math.isfinite(v)) and v >= minimum

def _strings(v):
    assert isinstance(v, list) and all(isinstance(x, str) for x in v)

def validate_output(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['archive','stats','index','lookup','range','verified']);assert isinstance(actual['archive'],str) and type(actual['verified']) is bool
    _fields(actual['stats'],['seen','unique','duplicates','uncompressed_bytes','compressed_bytes','ratio','chunks','mode'])
    for k in ('seen','unique','duplicates','uncompressed_bytes','compressed_bytes','chunks'):_num(actual['stats'][k],integer=True)
    _num(actual['stats']['ratio']);assert isinstance(actual['stats']['mode'],str)
    _fields(actual['index'],['keys']);assert isinstance(actual['index']['keys'],list)
    for e in actual['index']['keys']:
        _fields(e,['key','chunk','offset']);assert isinstance(e['key'],str);_num(e['chunk'],integer=True);_num(e['offset'],integer=True)
    assert isinstance(actual['lookup'],list)
    for e in actual['lookup']:
        _fields(e,['key','content']);assert isinstance(e['key'],str) and (e['content'] is None or isinstance(e['content'],str))
    _strings(actual['range'])
