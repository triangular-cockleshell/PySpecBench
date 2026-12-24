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
    _fields(actual,['columns','rows','errors']);_strings(actual['columns'])
    assert isinstance(actual['rows'],list) and isinstance(actual['errors'],list)
    for row in actual['rows']:assert isinstance(row,dict)
    for e in actual['errors']:
        _fields(e,['row','column','name','code','message']);_num(e['row'],integer=True);_num(e['column'],integer=True)
        assert e['name'] is None or isinstance(e['name'],str)
        assert isinstance(e['code'],str) and isinstance(e['message'],str)


# Types needed for safe FR projections; numeric range semantics remain API diagnostics.
def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['columns','rows','errors']);_strings(actual['columns'])
    assert isinstance(actual['rows'],list) and isinstance(actual['errors'],list)
    for row in actual['rows']:assert isinstance(row,dict)
    for e in actual['errors']:
        _fields(e,['row','column','name','code','message']);assert type(e['row']) is int and type(e['column']) is int
        assert e['name'] is None or isinstance(e['name'],str)
        assert isinstance(e['code'],str) and isinstance(e['message'],str)
