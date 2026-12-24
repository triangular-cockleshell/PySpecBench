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
    _fields(actual,['activation_order','status','hook_log','cycles','diagnostics']);_strings(actual['activation_order'])
    assert isinstance(actual['status'],dict) and all(v in {'activated','skipped','failed'} for v in actual['status'].values())
    assert isinstance(actual['hook_log'],dict)
    names={p['name'] for p in input_data['plugins']}
    assert set(actual['status'])==set(actual['hook_log'])==names, 'Semantic plugin maps must cover exactly the input plugins'
    for log in actual['hook_log'].values():
        assert isinstance(log,list)
        for e in log:
            _fields(e,['hook','args','result']);assert isinstance(e['hook'],str) and isinstance(e['args'],dict) and e['result'] in {'ok','failed'}
    assert isinstance(actual['cycles'],list)
    for c in actual['cycles']:_strings(c)
    assert isinstance(actual['diagnostics'],list)
    for d in actual['diagnostics']:
        _fields(d,['plugin','level','message']);assert all(isinstance(d[k],str) for k in ('plugin','level','message'))
        assert d['plugin'] in names and d['level'] in ('error','warning') and d['message'].strip()
