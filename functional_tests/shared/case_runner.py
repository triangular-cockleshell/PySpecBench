"""Trusted schema, expected values and semantic checks."""
from __future__ import annotations
import base64
import importlib
import pathlib
import re
import pytest
from .client import HarnessError
from .jsonutil import assert_matches, strict_load, validate_json
from .records import check

def load_cases(path):
    value = strict_load(pathlib.Path(path))
    if not isinstance(value, list):
        raise ValueError(f"Case document must be an array: {path}")
    return value

def safe_path(root, name):
    if not isinstance(name, str) or not name or "\x00" in name:
        raise ValueError("Fixture path must be nonempty")
    win = pathlib.PureWindowsPath(name)
    parts = pathlib.PurePosixPath(name.replace("\\", "/")).parts
    if win.drive or win.root or ":" in name or ".." in parts or name.startswith(("/", "\\")):
        raise ValueError(f"Fixture path escapes workdir: {name!r}")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
    if any(part.rstrip(" .") != part or part.split(".")[0].upper() in reserved for part in parts):
        raise ValueError(f"Fixture path uses a Windows device/alias: {name!r}")
    root = pathlib.Path(root).resolve()
    target = root.joinpath(*parts)
    cursor = root
    for part in parts:
        cursor = cursor / part
        if cursor.is_symlink() or (hasattr(cursor, "is_junction") and cursor.is_junction()):
            raise ValueError(f"Fixture path traverses a reparse point: {name!r}")
    if not target.resolve().is_relative_to(root):
        raise ValueError(f"Fixture path escapes workdir: {name!r}")
    return target

def write_case_files(case, workdir=None):
    root = pathlib.Path(workdir or pathlib.Path.cwd())
    for name, content in case.get("files", {}).items():
        try:
            target = safe_path(root, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, str):
                target.write_bytes(content.encode("utf-8"))
            elif isinstance(content, dict) and set(content) == {"base64"}:
                target.write_bytes(base64.b64decode(content["base64"], validate=True))
            else:
                raise ValueError(f"Invalid fixture content for {name}")
        except (OSError, ValueError, TypeError) as error:
            raise HarnessError(f"Trusted file fixture preparation failed: {name}: {error}") from error

def subject_path(root, name):
    """Unsafe paths supplied in subject output are subject failures, not fixture faults."""
    try:
        return safe_path(root, name)
    except ValueError as error:
        raise AssertionError("Returned file path is outside the allowed fixture tree: " + str(error)) from error

def case_input(case, workdir):
    """Resolve portable absolute-path negative tests inside the temporary workspace."""
    input_data = case["input"]
    if not isinstance(input_data, dict):
        return input_data
    materialized = input_data.copy()
    for field, value in input_data.items():
        if isinstance(value, dict) and set(value) == {"$absolute_test_path"}:
            target = safe_path(workdir, value["$absolute_test_path"])
            materialized[field] = str(target)
    return materialized


def run_case(solve, case, workdir, *, task_id=None):
    write_case_files(case, workdir)
    input_data = case_input(case, workdir)
    if task_id == 'P034':
        from functional_tests.P034.reference import capture_input
        capture_input(input_data, workdir)
    if case.get("expect_error"):
        with pytest.raises(ValueError) as error:
            solve(input_data)
        message = str(error.value)
        assert message, f"{case['name']}: error message must be nonempty"
        for text in case.get("error_contains", []):
            assert text.lower() in message.lower(), f"Exception must identify {text!r}"
        if "error_pattern" in case:
            assert re.search(case["error_pattern"], message), "Exception semantic pattern missing"
        return None
    return solve(input_data)

def assert_result_matches(result, expected, note="", *, tolerances=None, closed=False, exact_paths=None):
    assert_matches(result, expected, closed=closed, tolerances=tolerances, exact_paths=exact_paths)

def evaluate_case(task_id, solve, case, workdir):
    result = run_case(solve, case, workdir, task_id=task_id)
    if case.get("expect_error"):
        return
    validate_json(result)
    errors = []
    expected = case.get("expected", {})
    # A root exact selector must see the complete expected object, not the
    # per-field projections used for ordinary API diagnostics.
    if not isinstance(expected, dict) or "" in case.get("exact_paths", []):
        error = check("expected", lambda: assert_matches(result, expected, tolerances=case.get("tolerances"),
                                                       exact_paths=case.get("exact_paths")),
                      case.get("requirements", ["API"]))
        if error:
            errors.append(error)
    else:
        for key, value in expected.items():
            error = check(f"expected.{key}", lambda k=key, v=value:
                          assert_matches(result, {k: v}, tolerances=case.get("tolerances"),
                                         exact_paths=case.get("exact_paths")),
                          case.get("expectation_requirements", {}).get(key, ["API"]))
            if error:
                errors.append(error)
    if case.get("closed_output"):
        error = check("closed_output", lambda: assert_matches(result, expected, closed=True))
        if error:
            errors.append(error)
    declarations = case.get("checks", [])
    if declarations:
        module = importlib.import_module(f"functional_tests.{task_id}.checks")
        for declaration in declarations:
            function = getattr(module, declaration["name"])
            error = check(declaration.get("id", declaration["name"]),
                          lambda f=function, d=declaration: f(result, case["input"], workdir, d.get("args", {})),
                          declaration.get("requirements", []))
            if error:
                errors.append(error)
    assert not errors, "\n".join(errors)
