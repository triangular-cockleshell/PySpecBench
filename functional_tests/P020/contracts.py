"""Strict JSON and branch contracts for the v2 public solve interface."""
import math

def _json(v, path="$"):
    if v is None or type(v) in (bool, str, int):
        return
    if type(v) is float:
        assert math.isfinite(v), path + ": nonfinite JSON number"
        return
    if type(v) is list:
        for i, x in enumerate(v): _json(x, f"{path}[{i}]")
        return
    assert type(v) is dict and all(type(k) is str for k in v), path + ": not a JSON value"
    for k, x in v.items(): _json(x, path + "." + k)

def _shape(v, s, path="$", closed=False):
    if isinstance(s, tuple):
        kind, *rest = s
        if kind == "nullable":
            if v is not None: _shape(v, rest[0], path, closed)
        elif kind == "enum":
            assert type(v) is str and v in rest, (path, v, rest)
        elif kind == "map":
            assert type(v) is dict, path
            for k, x in v.items(): _shape(x, rest[0], path + "." + k, closed)
        return
    if isinstance(s, dict):
        assert type(v) is dict and (set(v) == set(s) if closed else set(s) <= set(v)), (path, set(v) if isinstance(v, dict) else v, set(s))
        for k, child in s.items(): _shape(v[k], child, path + "." + k, closed)
    elif isinstance(s, list):
        assert type(v) is list, path
        for i, x in enumerate(v): _shape(x, s[0], f"{path}[{i}]", closed)
    elif s in ("str", "nonempty"):
        assert type(v) is str and (s != "nonempty" or bool(v)), path
    elif s == "bool":
        assert type(v) is bool, path
    elif s in ("int", "positive"):
        assert type(v) is int and v >= (1 if s == "positive" else 0), path
    elif s in ("number", "float"):
        assert type(v) in ((float,) if s == "float" else (int, float)) and math.isfinite(v), path
    elif s == "json":
        _json(v, path)

SCHEMA = {"ticks":[{"tick":"int","allocations":[{"job_id":"str","tenant_id":"str","allocated_units":"positive","cumulative_units":"positive"}],"unallocated_units":"int"}],"jobs":[{"job_id":"str","status":("enum","completed","failed_deadline","queued","expired_ttl"),"start_tick":("nullable","int"),"completion_tick":("nullable","int"),"total_allocated":"int","wait_ticks":("nullable","int"),"starvation":"bool","reason":("nullable","str")}],"tenant_stats":[{"tenant_id":"str","jobs_submitted":"int","jobs_completed":"int","total_allocated":"int","avg_wait_ticks":("nullable","number"),"allocated_share":"number"}],"fairness":{"jain_index":"number","min_max_ratio":"number"}}

def validate_output(actual, input_data, workdir=None):
    _json(actual)
    _shape(actual, SCHEMA)

