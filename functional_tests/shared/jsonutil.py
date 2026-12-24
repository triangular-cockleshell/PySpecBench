"""Strict JSON domain and explicitly scoped comparisons."""
from __future__ import annotations
import json
import math
import re

def validate_json(value, path="$"):
    kind = type(value)
    if value is None or kind in (str, bool, int):
        return
    if kind is float:
        if not math.isfinite(value):
            raise ValueError(f"{path}: non-finite number")
        return
    if kind is list:
        for index, child in enumerate(value):
            validate_json(child, f"{path}[{index}]")
        return
    if kind is dict:
        for key, child in value.items():
            if type(key) is not str:
                raise ValueError(f"{path}: object key is not a string")
            validate_json(child, f"{path}.{key}")
        return
    raise ValueError(f"{path}: {kind.__name__} is not a JSON type")

def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result

def strict_loads(text):
    def reject(token):
        raise ValueError(f"Non-finite JSON token: {token}")
    value = json.loads(text, object_pairs_hook=_pairs, parse_constant=reject)
    validate_json(value)
    return value

def strict_load(path):
    return strict_loads(path.read_text(encoding="utf-8-sig"))

def json_equal(a, b):
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    return a == b

def exact_path_rules(paths):
    """Parse trusted JSON Pointers; '*' matches array indices, not arbitrary keys."""
    if paths is None:
        return ()
    if type(paths) is not list or any(type(p) is not str for p in paths):
        raise ValueError("exact_paths must be a list of JSON Pointer strings")
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate exact_paths declaration")
    rules = []
    for pointer in paths:
        if pointer and not pointer.startswith("/"):
            raise ValueError("exact_paths must use JSON Pointer syntax")
        if re.search(r"~(?![01])", pointer):
            raise ValueError("Invalid JSON Pointer escape in exact_paths")
        rules.append(tuple(p.replace("~1", "/").replace("~0", "~")
                           for p in pointer[1:].split("/")) if pointer else ())
    return tuple(rules)


def validate_exact_paths(expected, paths):
    for rule in exact_path_rules(paths):
        values = [expected]
        for segment in rule:
            following = []
            for value in values:
                if type(value) is dict and segment in value:
                    following.append(value[segment])
                elif type(value) is list:
                    if segment == "*":
                        following.extend(value)
                    elif re.fullmatch(r"0|[1-9][0-9]*", segment) and int(segment) < len(value):
                        following.append(value[int(segment)])
            values = following
        if not values:
            raise ValueError("exact_paths does not select an expected subtree: " + "/".join(rule))


def assert_matches(actual, expected, path="$", *, closed=False, tolerances=None,
                   exact_paths=None, _segments=(), _exact_rules=None):
    """Subset objects are intentional; arrays are ordered and exact length.
    Tolerances are declared by path, never inferred from a float value.
    """
    validate_json(actual)
    validate_json(expected)
    rules = exact_path_rules(exact_paths) if _exact_rules is None else _exact_rules
    if any(len(rule) == len(_segments) and all(
            (wanted == "*" and type(got) is int) or wanted == str(got)
            for wanted, got in zip(rule, _segments)) for rule in rules):
        assert json_equal(actual, expected), f"{path}: complete JSON subtree differs"
        return
    tolerances = tolerances or {}
    if type(expected) is dict:
        assert type(actual) is dict, f"{path}: expected object"
        assert expected.keys() <= actual.keys(), f"{path}: missing keys {expected.keys() - actual.keys()}"
        if closed:
            assert expected.keys() == actual.keys(), f"{path}: unexpected keys"
        for key, value in expected.items():
            assert_matches(actual[key], value, f"{path}.{key}", closed=closed, tolerances=tolerances,
                           _segments=_segments + (key,), _exact_rules=rules)
    elif type(expected) is list:
        assert type(actual) is list, f"{path}: expected array"
        assert len(actual) == len(expected), f"{path}: array length differs"
        for index, (got, wanted) in enumerate(zip(actual, expected)):
            assert_matches(got, wanted, f"{path}[{index}]", closed=closed, tolerances=tolerances,
                           _segments=_segments + (index,), _exact_rules=rules)
    elif path in tolerances:
        assert type(actual) in (int, float) and type(expected) in (int, float), f"{path}: expected number"
        tolerance = tolerances[path]
        assert math.isclose(actual, expected, rel_tol=tolerance.get("relative", 0),
                            abs_tol=tolerance.get("absolute", 0)), f"{path}: {actual!r} != {expected!r}"
    else:
        assert json_equal(actual, expected), f"{path}: {actual!r} != {expected!r}"
