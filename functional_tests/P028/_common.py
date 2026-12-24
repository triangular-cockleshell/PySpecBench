"""Small strict assertions used only by the migrated evaluation tests."""
import json
import math


def keys(value, required, optional=(), closed=False):
    assert type(value) is dict
    assert set(required) <= value.keys()
    if closed:
        assert value.keys() <= set(required) | set(optional)


def integer(value, minimum=0):
    assert type(value) is int and value >= minimum


def number(value):
    assert type(value) in (int, float)
    if type(value) is float:
        assert math.isfinite(value)


def text(value, nullable=False, nonempty=False):
    if nullable and value is None:
        return
    assert type(value) is str
    if nonempty:
        assert value.strip()


def json_value(value):
    if value is None or type(value) in (str, bool):
        return
    if type(value) in (int, float):
        number(value)
    elif type(value) is list:
        for item in value:
            json_value(item)
    else:
        assert type(value) is dict
        assert all(type(key) is str for key in value)
        for item in value.values():
            json_value(item)


def canonical(value):
    json_value(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def json_chain(*values):
    """Compare a chain without re-evaluating any argument (including solve calls)."""
    from functional_tests.shared.jsonutil import json_equal
    return all(json_equal(a, b) for a, b in zip(values, values[1:]))
