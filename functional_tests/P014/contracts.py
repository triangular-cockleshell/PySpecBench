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
    _fields(actual,['deliveries','offsets','topic_counts','undelivered','duplicates_skipped'])
    assert isinstance(actual['deliveries'],dict) and isinstance(actual['offsets'],dict) and isinstance(actual['topic_counts'],dict)
    for v in actual['deliveries'].values():_strings(v)
    for v in actual['offsets'].values():_num(v,integer=True)
    for v in actual['topic_counts'].values():_num(v,minimum=1,integer=True)
    _strings(actual['undelivered']);assert isinstance(actual['duplicates_skipped'],list)
    for d in actual['duplicates_skipped']:
        _fields(d,['id','original_offset']);assert isinstance(d['id'],str);_num(d['original_offset'],1,True)


def _shape_num(value, minimum=0, integer=False):
    # Ranges are public semantics; finite typed numbers remain safe to inspect.
    assert type(value) in ((int,) if integer else (int,float))
    assert type(value) is int or math.isfinite(value)

def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['deliveries','offsets','topic_counts','undelivered','duplicates_skipped'])
    assert isinstance(actual['deliveries'],dict) and isinstance(actual['offsets'],dict) and isinstance(actual['topic_counts'],dict)
    for v in actual['deliveries'].values():_strings(v)
    for v in actual['offsets'].values():_shape_num(v,integer=True)
    for v in actual['topic_counts'].values():_shape_num(v,minimum=1,integer=True)
    _strings(actual['undelivered']);assert isinstance(actual['duplicates_skipped'],list)
    for d in actual['duplicates_skipped']:
        _fields(d,['id','original_offset']);assert isinstance(d['id'],str);_shape_num(d['original_offset'],1,True)
