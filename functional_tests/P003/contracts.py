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
    _fields(actual,['decisions','summary']);assert isinstance(actual['decisions'],list)
    for d in actual['decisions']:
        _fields(d,['id','allowed','remaining','retry_after']);assert isinstance(d['id'],str) and type(d['allowed']) is bool
        _num(d['remaining']);_num(d['retry_after'])
    _fields(actual['summary'],['allowed','denied','keys'])
    for k in ('allowed','denied','keys'):_num(actual['summary'][k],integer=True)


def _shape_num(value, minimum=0, integer=False):
    # Ranges are public semantics; finite typed numbers remain safe to inspect.
    assert type(value) in ((int,) if integer else (int,float))
    assert type(value) is int or math.isfinite(value)

def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['decisions','summary']);assert isinstance(actual['decisions'],list)
    for d in actual['decisions']:
        _fields(d,['id','allowed','remaining','retry_after']);assert isinstance(d['id'],str) and type(d['allowed']) is bool
        _shape_num(d['remaining']);_shape_num(d['retry_after'])
    _fields(actual['summary'],['allowed','denied','keys'])
    for k in ('allowed','denied','keys'):_shape_num(actual['summary'][k],integer=True)
