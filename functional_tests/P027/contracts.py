"""Strict JSON and branch contracts for the v2 public solve interface."""
import math
import re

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

SCHEMA = {"results":["json"],"summary":{"operations":"int","live_keys":"int"}}

def validate_output(actual, input_data, workdir=None):
    _json(actual)
    _shape(actual, SCHEMA)
    assert len(actual["results"]) == len(input_data["operations"])
    for r, op in zip(actual["results"],input_data["operations"]):
        assert r["op"] == op["op"]
        kind = r["op"]
        fields = {"op":"str"}
        if kind in ("put","delete"): fields["key"] = "str"
        elif kind == "get": fields.update(key="str",found="bool",deleted="bool",value="json")
        elif kind == "stats": fields["stats"] = {"total_records":"int","live_keys":"int","tombstones":"int","segments":[{"path":"nonempty","records":"int","bytes":"int"}]}
        elif kind == "export": fields["snapshot"] = {"checksum":"nonempty","entries":[{"key":"str","value":"json"}]}
        elif kind == "inspect_storage":
            fields["storage"] = {"segments":[{"path":"nonempty","bytes":"int","records":[{"offset":"int","length":"positive","checksum":{"algorithm":("enum","sha256","crc32","xxh64","xxh3_64","xxh3_128"),"encoding":("enum","raw_big_endian","raw_little_endian","hex_lower","hex_upper"),"offset":"int","length":"positive","covered_ranges":[{"offset":"int","length":"positive"}]}}]}]}
        else: assert kind in ("batch_put","compact","close","reopen")
        # The operation envelope is exact; nested ordinary reports require their documented keys.
        assert set(r)==set(fields), "unexpected operation-result field"
        _shape(r,fields)
        if kind == "get":
            assert not (r["found"] and r["deleted"])
            if not r["found"]: assert r["value"] is None
        if kind == "export":
            assert re.fullmatch(r"[0-9a-f]{64}",r["snapshot"]["checksum"]), "export checksum is lowercase SHA256 hex"
            assert all(set(entry)=={"key","value"} for entry in r["snapshot"]["entries"])
        if kind == "inspect_storage":
            for segment in r["storage"]["segments"]:
                for record in segment["records"]:
                    assert record["length"] >= 2 and record["checksum"]["covered_ranges"], "inspection record requires a real integrity-covered payload"

