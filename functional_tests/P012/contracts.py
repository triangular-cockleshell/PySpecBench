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
    _fields(actual,['traces','orphans','stats']);assert isinstance(actual['traces'],list)
    for t in actual['traces']:
        _fields(t,['trace_id','status','start_time','end_time','duration_ms','event_count','events','warnings'])
        assert all(isinstance(t[k],str) for k in ('trace_id','status','start_time','end_time'));_num(t['duration_ms']);_num(t['event_count'],integer=True);_strings(t['warnings'])
        assert isinstance(t['events'],list)
        for e in t['events']:
            _fields(e,['log_id','trace_id','parent_id','timestamp','event','severity','service','attributes'])
            for k in ('log_id','trace_id','timestamp','event','severity','service'):assert isinstance(e[k],str)
            assert e['parent_id'] is None or isinstance(e['parent_id'],str)
    assert isinstance(actual['orphans'],list)
    for o in actual['orphans']:
        _fields(o,['log_id','parent_id']);assert isinstance(o['log_id'],str) and isinstance(o['parent_id'],str)
    _fields(actual['stats'],['total_logs','total_traces','complete','incomplete','out_of_order','max_trace_events','orphan_count','warning_count'])
    for k in ('total_logs','total_traces','complete','incomplete','out_of_order','max_trace_events','orphan_count','warning_count'):_num(actual['stats'][k],integer=True)


# Types needed for safe FR projections; numeric range semantics remain API diagnostics.
def validate_structure(actual, input_data, workdir):
    _json(actual)
    _fields(actual,['traces','orphans','stats']);assert isinstance(actual['traces'],list)
    for t in actual['traces']:
        _fields(t,['trace_id','status','start_time','end_time','duration_ms','event_count','events','warnings'])
        assert all(isinstance(t[k],str) for k in ('trace_id','status','start_time','end_time'));assert type(t['duration_ms']) in (int,float);assert type(t['event_count']) is int;_strings(t['warnings'])
        assert isinstance(t['events'],list)
        for e in t['events']:
            _fields(e,['log_id','trace_id','parent_id','timestamp','event','severity','service','attributes'])
            for k in ('log_id','trace_id','timestamp','event','severity','service'):assert isinstance(e[k],str)
            assert e['parent_id'] is None or isinstance(e['parent_id'],str)
    assert isinstance(actual['orphans'],list)
    for o in actual['orphans']:
        _fields(o,['log_id','parent_id']);assert isinstance(o['log_id'],str) and isinstance(o['parent_id'],str)
    _fields(actual['stats'],['total_logs','total_traces','complete','incomplete','out_of_order','max_trace_events','orphan_count','warning_count'])
    for k in ('total_logs','total_traces','complete','incomplete','out_of_order','max_trace_events','orphan_count','warning_count'):assert type(actual['stats'][k]) is int
