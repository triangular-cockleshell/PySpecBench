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
    _fields(actual,['findings','summary']);assert isinstance(actual['findings'],list)
    for f in actual['findings']:
        _fields(f,['file','line','column','key','rule','risk','snippet'])
        for k in ('file','key','rule','risk','snippet'):assert isinstance(f[k],str)
        _num(f['line'],1,True);_num(f['column'],1,True)
    _fields(actual['summary'],['files','findings','critical','high'])
    for k in ('files','findings','critical','high'):_num(actual['summary'][k],integer=True)


# Types needed for safe FR projections; numeric range semantics remain API diagnostics.
def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['findings','summary']);assert isinstance(actual['findings'],list)
    for f in actual['findings']:
        _fields(f,['file','line','column','key','rule','risk','snippet'])
        for k in ('file','key','rule','risk','snippet'):assert isinstance(f[k],str)
        assert type(f['line']) is int and type(f['column']) is int
    _fields(actual['summary'],['files','findings','critical','high'])
    for k in ('files','findings','critical','high'):assert type(actual['summary'][k]) is int
