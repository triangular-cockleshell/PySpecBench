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

def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['path','total_cost','path_length','steps','no_path','explored_count'])
    assert type(actual['no_path']) is bool and type(actual['explored_count']) is int
    if actual['path'] is not None:
        assert isinstance(actual['path'],list)
        for c in actual['path']:assert isinstance(c,list) and len(c)==2 and all(type(v) is int for v in c)
    for key in ('path_length','steps'):
        assert actual[key] is None or type(actual[key]) is int
    assert actual['total_cost'] is None or type(actual['total_cost']) in (int,float)


def validate_output(actual, input_data, workdir):
    validate_structure(actual,input_data,workdir)
    _num(actual['explored_count'],integer=True)
    if actual['no_path']:assert all(actual[k] is None for k in ('path','total_cost','path_length','steps'))
    else:
        assert isinstance(actual['path'],list)
        for c in actual['path']:assert isinstance(c,list) and len(c)==2 and all(type(v) is int for v in c)
        _num(actual['total_cost']);_num(actual['path_length'],integer=True);_num(actual['steps'],integer=True)
