"""Run the raw static checks for one task on receiver-selected Python sources."""

import argparse
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .local import run_local
from .sonar import run_sonar
from .source import prepare_view, production_files
from .structure import analyze_view


PACKAGE = Path(__file__).parent
TASKS = tuple(f"P{number:03d}" for number in range(1, 41))
TOOLS = ("ruff", "bandit", "pylint", "ast", "sonar")


def _timeout(value):
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("expected a positive, finite timeout")
    return seconds


def _arguments():
    parser = argparse.ArgumentParser(
        description="Write raw static-analysis results for one task.",
        epilog="By default scans the Python tree with Ruff, Bandit, Pylint and AST. "
               "Point SOURCE at production code, or use repeated --file arguments. "
               "For Sonar, select a project key and set SONAR_HOST_URL and SONAR_TOKEN.",
    )
    parser.add_argument("task", choices=TASKS, metavar="TASK", help="dataset task ID (P001-P040)")
    parser.add_argument("source", type=Path, help="production .py file or source directory")
    parser.add_argument("output", type=Path, help="new or empty results directory")
    parser.add_argument("--file", action="append", help="limit a source directory to a relative .py file (repeatable)")
    parser.add_argument("--tool", choices=TOOLS, action="append", help="restrict analyzers (repeatable)")
    parser.add_argument("--timeout", type=_timeout, default=600.0, help="seconds allowed per analyzer (default 600)")
    parser.add_argument("--sonar-project-key", help="use an existing, dedicated SonarQube project")
    parser.add_argument("--sonar-scanner", default="sonar-scanner", help="Scanner command or path")
    return parser, parser.parse_args()


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _check(tool, view, files, output, args):
    if tool == "ast":
        result = analyze_view(view, files)
        _write_json(output / "ast.json", result)
        return {"state": result["state"], "reason": result.get("reason"), "raw_file": "ast.json"}
    if tool == "sonar":
        host, token = os.environ.get("SONAR_HOST_URL"), os.environ.get("SONAR_TOKEN")
        if not all((args.sonar_project_key, host, token)):
            return {"state": "not_configured", "reason": "sonar_project_key_host_and_token_required"}
        return run_sonar(
            view, output, scanner=args.sonar_scanner, project_key=args.sonar_project_key,
            host_url=host, token=token, timeout=args.timeout,
        )
    return run_local(tool, view, files, output, timeout=args.timeout)


def main():
    parser, args = _arguments()
    preset = json.loads((PACKAGE / args.task / "config.json").read_bytes())
    selected = tuple(dict.fromkeys(args.tool or preset["tools"]))
    if args.tool is None and not args.sonar_project_key:
        selected = tuple(tool for tool in selected if tool != "sonar")
    try:
        source = args.source.resolve(strict=True)
        if source.is_file():
            if args.file:
                raise ValueError("--file requires a source directory")
            files = production_files(source.parent, [source.name])
            source = source.parent
        elif source.is_dir():
            files = production_files(source, args.file)
        else:
            raise ValueError("SOURCE must be a .py file or directory")
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        if any(output.iterdir()):
            raise ValueError("OUTPUT must be new or empty")
    except (OSError, ValueError) as error:
        parser.error(str(error))

    results = {}
    if not files:
        results = {tool: {"state": "not_applicable", "reason": "no_python_sources"} for tool in selected}
    else:
        with TemporaryDirectory(prefix="static-analysis-") as directory:
            view = Path(directory).resolve(strict=True)
            try:
                prepare_view(source, view, files)
            except (OSError, ValueError) as error:
                results = {
                    tool: {"state": "undetermined", "reason": "source_view_error", "detail": str(error)}
                    for tool in selected
                }
            else:
                for tool in selected:
                    results[tool] = _check(tool, view, files, output, args)
    _write_json(output / "status.json", {"task_id": preset["task_id"], "files": files, "tools": results})
    return 2 if any(result["state"] not in {"valid", "not_applicable"} for result in results.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
