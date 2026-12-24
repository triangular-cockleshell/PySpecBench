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
    _fields(actual,['operations','circuit_log']);assert isinstance(actual['operations'],list)
    for o in actual['operations']:
        _fields(o,['id','status','attempts']);assert isinstance(o['id'],str) and o['status'] in {'success','failed','exhausted','circuit_open'}
        assert isinstance(o['attempts'],list)
        for a in o['attempts']:
            _fields(a,['index','time','outcome','delay']);_num(a['index'],1,True);_num(a['time']);_num(a['delay']);assert isinstance(a['outcome'],str)
    assert isinstance(actual['circuit_log'],list)
    for e in actual['circuit_log']:
        _fields(e,['time','key','event','operation']);_num(e['time']);assert all(isinstance(e[k],str) for k in ('key','event','operation'))


def _shape_num(value, minimum=0, integer=False):
    # Ranges are public semantics; finite typed numbers remain safe to inspect.
    assert type(value) in ((int,) if integer else (int,float))
    assert type(value) is int or math.isfinite(value)

def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['operations','circuit_log']);assert isinstance(actual['operations'],list)
    for o in actual['operations']:
        _fields(o,['id','status','attempts']);assert isinstance(o['id'],str) and isinstance(o['status'],str)
        assert isinstance(o['attempts'],list)
        for a in o['attempts']:
            _fields(a,['index','time','outcome','delay']);_shape_num(a['index'],1,True);_shape_num(a['time']);_shape_num(a['delay']);assert isinstance(a['outcome'],str)
    assert isinstance(actual['circuit_log'],list)
    for e in actual['circuit_log']:
        _fields(e,['time','key','event','operation']);_shape_num(e['time']);assert all(isinstance(e[k],str) for k in ('key','event','operation'))
