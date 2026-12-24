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
    _fields(actual,['valid','violations','normalized_toml']);assert type(actual['valid']) is bool
    assert isinstance(actual['violations'],list) and (actual['normalized_toml'] is None or isinstance(actual['normalized_toml'],str))
    for v in actual['violations']:
        _fields(v,['path','code','message','severity']);assert all(isinstance(v[k],str) for k in ('path','code','message','severity'))
        for k in ('line','column'):
            if k in v:_num(v[k],1,True)


def validate_output(actual, input_data, workdir):
    validate_structure(actual,input_data,workdir)
    assert actual['valid'] is (not actual['violations'])
    for violation in actual['violations']:
        assert violation['severity']=='error' and violation['message'].strip()
    if not input_data.get('emit_normalized',False):
        assert actual['normalized_toml'] is None
