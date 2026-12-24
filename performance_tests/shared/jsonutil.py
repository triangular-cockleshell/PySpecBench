"""Finite JSON encoding and file hashing for workload checks."""
import hashlib
import json
import math
from pathlib import Path


def validate_json(value, active=None):
    kind = type(value)
    if value is None or kind in (bool, int, str):
        return
    if kind is float and math.isfinite(value):
        return
    if active is None:
        active = set()
    if kind not in (list, dict) or id(value) in active:
        raise TypeError("Value is outside the finite, acyclic JSON domain")
    if kind is dict and not all(type(k) is str for k in value):
        raise TypeError("JSON object keys must be strings")
    active.add(id(value))
    try:
        for item in value.values() if kind is dict else value:
            validate_json(item, active)
    finally:
        active.remove(id(value))


def encode_report(value):
    """Encode a validated report using the original serialization workload."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def json_bytes(value):
    validate_json(value)
    return encode_report(value)


def file_digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()
