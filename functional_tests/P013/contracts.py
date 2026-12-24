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
    _fields(actual,['evaluations','audit']);assert isinstance(actual['evaluations'],list) and isinstance(actual['audit'],list)
    for e in actual['evaluations']+actual['audit']:
        _fields(e,['context_index','flag','value','matched_rule']);_num(e['context_index'],integer=True)
        assert isinstance(e['flag'],str) and type(e['value']) is bool and (e['matched_rule'] is None or isinstance(e['matched_rule'],str))
    for e in actual['audit']:_fields(e,['context_hash']);assert isinstance(e['context_hash'],str)
