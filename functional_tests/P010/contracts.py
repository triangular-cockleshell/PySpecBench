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
    _fields(actual,['jobs','stations','system']);assert isinstance(actual['jobs'],list)
    for j in actual['jobs']:
        _fields(j,['id','status','milestones','turnaround']);assert isinstance(j['id'],str) and j['status'] in {'completed','rejected'};_num(j['turnaround'])
        assert isinstance(j['milestones'],list)
        for m in j['milestones']:
            _fields(m,['event','station','time']);assert isinstance(m['event'],str) and (m['station'] is None or isinstance(m['station'],str));_num(m['time'])
    assert isinstance(actual['stations'],list)
    for s in actual['stations']:
        _fields(s,['id','utilization','avg_queue','max_queue','avg_wait','throughput','rejected']);assert isinstance(s['id'],str)
        for k in ('utilization','avg_queue','avg_wait'):_num(s[k])
        for k in ('max_queue','throughput','rejected'):_num(s[k],integer=True)
    _fields(actual['system'],['makespan','avg_turnaround','avg_wait','completed','rejected'])
    for k in ('makespan','avg_turnaround','avg_wait'):_num(actual['system'][k])
    for k in ('completed','rejected'):_num(actual['system'][k],integer=True)


def _shape_num(value, minimum=0, integer=False):
    # Ranges are public semantics; finite typed numbers remain safe to inspect.
    assert type(value) in ((int,) if integer else (int,float))
    assert type(value) is int or math.isfinite(value)

def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['jobs','stations','system']);assert isinstance(actual['jobs'],list)
    for j in actual['jobs']:
        _fields(j,['id','status','milestones','turnaround']);assert isinstance(j['id'],str) and isinstance(j['status'],str);_shape_num(j['turnaround'])
        assert isinstance(j['milestones'],list)
        for m in j['milestones']:
            _fields(m,['event','station','time']);assert isinstance(m['event'],str) and (m['station'] is None or isinstance(m['station'],str));_shape_num(m['time'])
    assert isinstance(actual['stations'],list)
    for s in actual['stations']:
        _fields(s,['id','utilization','avg_queue','max_queue','avg_wait','throughput','rejected']);assert isinstance(s['id'],str)
        for k in ('utilization','avg_queue','avg_wait'):_shape_num(s[k])
        for k in ('max_queue','throughput','rejected'):_shape_num(s[k],integer=True)
    _fields(actual['system'],['makespan','avg_turnaround','avg_wait','completed','rejected'])
    for k in ('makespan','avg_turnaround','avg_wait'):_shape_num(actual['system'][k])
    for k in ('completed','rejected'):_shape_num(actual['system'][k],integer=True)
