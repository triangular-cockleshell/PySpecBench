"""Declarative, deterministic task profiles. No subject code is imported here."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Iterable
import math

@dataclass(frozen=True)
class Profile:
    id: str
    title: str
    sizes: tuple[int, ...]
    kind: str = "time"
    default: bool = False
    unit: str = "items"
    timeout_seconds: int = 300
    metadata: dict = field(default_factory=dict)
    stage_note: str = "whole solve"

    def record(self):
        value = asdict(self)
        value["sizes"] = list(value["sizes"])
        return value

@dataclass
class Fixture:
    calls: Iterable[dict]
    preparation_calls: Iterable[dict] = ()
    metadata: dict = field(default_factory=dict)

class BaseChecker:
    def check(self, index, input_data, result):
        raise NotImplementedError
    def check_preparation(self, index, input_data, result):
        raise NotImplementedError("Preparation must have an explicit trusted check")
    def verification_calls(self):
        return ()
    def check_verification(self, index, input_data, result):
        raise NotImplementedError("Verification must have an explicit trusted check")
    def finish(self):
        return None

def require(condition, message="Contract assertion failed"):
    if not condition:
        raise AssertionError(message)

def json_equal(a, b):
    """Deep JSON equality, keeping booleans distinct from numeric values."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is bool and type(b) is bool and a == b
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    if type(a) is list:
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    return a == b

def equal(actual, expected, message="Unexpected JSON value"):
    require(json_equal(actual, expected), message)

def close(actual, expected, *, abs_tol=1e-9, rel_tol=0.0, message="Unexpected numeric value"):
    require(type(actual) in (int, float) and math.isfinite(actual)
            and math.isclose(actual, expected, abs_tol=abs_tol, rel_tol=rel_tol), message)

def contained_report(actual, expected, path="$", *, numeric_tolerance=None):
    """Required report fields only; callers use equal() for complete user data."""
    if type(expected) is dict:
        require(type(actual) is dict, path + " must be an object")
        for key, value in expected.items():
            require(key in actual, path + "/" + key + " is absent")
            contained_report(actual[key], value, path + "/" + key, numeric_tolerance=numeric_tolerance)
    elif type(expected) is list:
        require(type(actual) is list and len(actual) == len(expected), path + " length/type differs")
        for index, (a, b) in enumerate(zip(actual, expected)):
            contained_report(a, b, path + "/" + str(index), numeric_tolerance=numeric_tolerance)
    elif type(expected) is float and numeric_tolerance is not None:
        close(actual, expected, abs_tol=numeric_tolerance, message=path + " value differs")
    else:
        equal(actual, expected, path + " value differs")
