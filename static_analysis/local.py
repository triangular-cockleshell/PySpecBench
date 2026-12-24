"""Run the three local scanners against a prepared production-source view."""

from __future__ import annotations

from importlib.metadata import Distribution, PackageNotFoundError, distribution
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import time


CONFIGS = Path(__file__).resolve().with_name("configs")
TOOLS = ("ruff", "bandit", "pylint")


def _ruff_binary(package: Distribution) -> str:
    name = "ruff.exe" if os.name == "nt" else "ruff"
    for entry in package.files or ():
        if entry.name == name:
            path = Path(package.locate_file(entry)).resolve()
            if path.is_file():
                return str(path)
    for path in (Path(sysconfig.get_path("scripts")) / name, Path(package.locate_file("bin")) / name):
        if path.is_file():
            return str(path.resolve())
    raise FileNotFoundError("Ruff executable not found in the installed distribution")


def _command(tool: str, package: Distribution, root: Path) -> list[str]:
    python = [sys.executable, "-I", "-B", "-X", "utf8"]
    if tool == "ruff":
        return [
            _ruff_binary(package), "check", "--config", str(CONFIGS / "ruff.toml"),
            "--no-cache",
        ]
    if tool == "bandit":
        return [
            *python, "-m", tool, "-r", ".", "-f", "json", "-q", "--ignore-nosec",
            "--severity-level", "all", "--confidence-level", "all",
            "-c", str(CONFIGS / "bandit.yaml"),
        ]
    # Keep explicit paths (including .PY) without exceeding Windows' command-line limit.
    return [
        *python, "-c",
        "import json, sys, pylint\n"
        "pylint.modify_sys_path()\n"
        "pylint.run_pylint(sys.argv[1:] + json.load(sys.stdin))",
        "--rcfile", str(CONFIGS / "pylintrc"), "--source-roots", str(root),
        "--recursive=y", "--jobs=1", "--output-format=json",
    ]


def _execute(command: list[str], root: Path, timeout: float, *, payload: bytes | None = None) -> subprocess.CompletedProcess:
    allowed = {
        "SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "TMPDIR",
        "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    }
    environment = {name: value for name, value in os.environ.items() if name.upper() in allowed}
    environment.update({"RAYON_NUM_THREADS": "1", "NO_COLOR": "1"})
    return subprocess.run(
        command,
        cwd=root,
        env=environment,
        stdin=subprocess.DEVNULL if payload is None else None,
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def _covered_paths(root: Path, reported: list[str]) -> list[str]:
    return sorted((root / name).resolve().relative_to(root).as_posix() for name in reported)


def _validate_report(tool: str, data: object, root: Path, files: list[str]) -> str | None:
    if tool == "ruff":
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            return "unexpected_report_format"
        if any(item.get("code") == "invalid-syntax" for item in data):
            return "source_parse_error"
        return None
    if tool == "bandit":
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("results"), list)
            or not isinstance(data.get("metrics"), dict)
        ):
            return "unexpected_report_format"
        if data.get("errors"):
            return "source_parse_error"
        covered = [name for name in data["metrics"] if name != "_totals"]
        try:
            if _covered_paths(root, covered) != files:
                return "file_coverage_mismatch"
        except (ValueError, OSError, RuntimeError):
            return "file_coverage_mismatch"
        return None

    if not isinstance(data, list):
        return "unexpected_report_format"
    for message in data:
        identifier = message.get("message-id") if isinstance(message, dict) else None
        if not isinstance(identifier, str):
            return "unexpected_report_format"
        if identifier.startswith("F") or identifier == "E0001":
            return "source_analysis_error"
    return None


def _write_output(output: Path, name: str, data: bytes) -> str:
    with (output / name).open("xb") as stream:
        stream.write(data)
    return name


def run_local(tool: str, view_root: Path, files: list[str], output: Path, *, timeout: float) -> dict:
    """Return scanner status and relative evidence paths for one prepared file set."""
    if tool not in TOOLS:
        raise ValueError(f"Unknown local scanner: {tool}")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive finite number")

    view_root = view_root.resolve()
    files = sorted(files)
    result = {
        "state": "undetermined", "reason": None, "version": None, "exit_code": None,
        "raw_file": None, "stderr_file": None, "files_analyzed": [],
    }
    if not files:
        return dict(result, state="not_applicable", reason="no_python_sources")

    raw_name = f"{tool}.json"
    stderr_name = f"{tool}.stderr.txt"
    try:
        package = distribution(tool)
    except PackageNotFoundError:
        return dict(result, reason="tool_not_installed")
    result["version"] = package.version
    if any(os.path.lexists(output / name) for name in (raw_name, stderr_name)):
        return dict(result, reason="output_exists")

    started = time.monotonic()
    stderr = b""
    try:
        command = _command(tool, package, view_root)
        payload = None
        if tool == "pylint":
            payload = json.dumps([f"./{name}" for name in files]).encode("utf-8")
        if tool == "ruff":
            listing = _execute([*command, "--show-files", "."], view_root, timeout)
            stderr = listing.stderr
            reported = listing.stdout.decode("utf-8-sig").splitlines()
            if listing.returncode != 0 or _covered_paths(view_root, reported) != files:
                result.update(reason="file_coverage_mismatch", exit_code=listing.returncode)
            command.extend(("--ignore-noqa", "--output-format", "json", "."))

        if result["reason"] is None:
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                result["reason"] = "tool_timeout"
            else:
                completed = _execute(command, view_root, remaining, payload=payload)
                stderr += completed.stderr
    except subprocess.TimeoutExpired as error:
        stderr += error.stderr or b""
        result["reason"] = "tool_timeout"
    except (OSError, ValueError, RuntimeError):
        result["reason"] = "tool_start_or_coverage_error"

    if stderr:
        result["stderr_file"] = _write_output(output, stderr_name, stderr)
    if result["reason"] is not None:
        return result

    result["exit_code"] = completed.returncode
    try:
        data = json.loads(completed.stdout)
    except (ValueError, UnicodeError):
        return dict(result, reason="invalid_tool_json")

    result["raw_file"] = _write_output(output, raw_name, completed.stdout)
    if b"Traceback (most recent call last):" in stderr:
        return dict(result, reason="tool_traceback")
    allowed_codes = range(32) if tool == "pylint" else (0, 1)
    if completed.returncode not in allowed_codes:
        return dict(result, reason="tool_exit_error")
    reason = _validate_report(tool, data, view_root, files)
    if reason is not None:
        return dict(result, reason=reason)
    return dict(result, state="valid", files_analyzed=files)
