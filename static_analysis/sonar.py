"""Collect raw output from an explicitly configured SonarQube project."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


_METRICS = (
    "ncloc", "complexity", "cognitive_complexity", "duplicated_lines",
    "duplicated_lines_density", "functions", "files",
)
_PROPERTIES = """\
sonar.sources=.
sonar.tests=
sonar.inclusions=**/*.py,**/*.pY,**/*.Py,**/*.PY
sonar.exclusions=
sonar.test.exclusions=**/*
sonar.cpd.exclusions=
sonar.scm.disabled=true
sonar.python.version=3.13
sonar.sourceEncoding=UTF-8
sonar.python.analysis.threads=1
sonar.threads=1
sonar.cpd.py.minimumTokens=100
sonar.cpd.py.minimumLines=10
sonar.qualitygate.wait=false
sonar.scanner.skipJreProvisioning=true
sonar.working.directory=../scanner-work
"""
_SCANNER_ENVIRONMENT = {
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
    "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "JAVA_HOME", "SONAR_USER_HOME",
}
_PROJECT_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,400}")
_TOKEN = re.compile(r"[A-Za-z0-9_.~+/-]+=*")
_ID = re.compile(r"[A-Za-z0-9_.:-]+")


class SonarError(RuntimeError):
    """A scan or export could not be established as complete."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SonarError("sonar_api_redirect")


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise SonarError("sonar_timeout")
    return seconds


class _SonarClient:
    def __init__(self, url, token, deadline):
        self.url = url
        self.token = token
        self.deadline = deadline
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def request(self, endpoint, **parameters):
        query = urlencode(parameters)
        url = self.url + endpoint + (f"?{query}" if query else "")
        request = Request(url, headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"})
        try:
            with self.opener.open(request, timeout=min(30.0, _remaining(self.deadline))) as response:
                data = json.load(response)
        except HTTPError as error:
            raise SonarError(f"sonar_api_http_{error.code}") from None
        except (OSError, UnicodeError, ValueError):
            raise SonarError("sonar_api_response_unavailable") from None
        if not isinstance(data, dict):
            raise SonarError("sonar_api_response_invalid")
        _remaining(self.deadline)
        return data

    def pages(self, endpoint, field, **parameters):
        rows = []
        keys = set()
        page = 1
        total = None
        while True:
            response = self.request(endpoint, **parameters, p=page, ps=500)
            paging = response.get("paging", {})
            count = paging.get("total", response.get("total")) if isinstance(paging, dict) else None
            batch = response.get(field)
            if (type(count) is not int or count < 0 or (total is not None and count != total)
                    or not isinstance(batch, list) or len(rows) + len(batch) > count):
                raise SonarError("sonar_api_pagination_invalid")
            for row in batch:
                key = row.get("key") if isinstance(row, dict) else None
                if not isinstance(key, str) or not key or key in keys:
                    raise SonarError("sonar_api_pagination_invalid")
                keys.add(key)
            rows.extend(batch)
            if len(rows) == count:
                return rows
            if not batch:
                raise SonarError("sonar_api_pagination_incomplete")
            total = count
            page += 1

    def latest_analysis(self, project_key):
        analyses = self.request("/api/project_analyses/search", project=project_key, ps=1).get("analyses")
        if not isinstance(analyses, list) or not analyses or not isinstance(analyses[0], dict):
            raise SonarError("sonar_analysis_unavailable")
        return analyses[0].get("key")


def _export_analysis(client, project_key, analysis_id, expected_paths):
    if client.latest_analysis(project_key) != analysis_id:
        raise SonarError("sonar_analysis_changed")
    components = client.pages("/api/components/tree", "components", component=project_key, qualifiers="FIL")
    paths = [component.get("path") for component in components]
    if any(not isinstance(path, str) for path in paths) or sorted(paths) != expected_paths:
        raise SonarError("sonar_source_coverage_incomplete")

    issues = client.pages("/api/issues/search", "issues", componentKeys=project_key, resolved="false")
    hotspots = client.pages("/api/hotspots/search", "hotspots", projectKey=project_key)
    measures = client.request("/api/measures/component", component=project_key, metricKeys=",".join(_METRICS))
    component = measures.get("component")
    if (not isinstance(component, dict) or component.get("key") != project_key
            or not isinstance(component.get("measures"), list)):
        raise SonarError("sonar_measures_unavailable")

    duplications = {}
    for entry in components:
        details = client.request("/api/duplications/show", key=entry["key"])
        if not isinstance(details.get("duplications"), list) or not isinstance(details.get("files"), dict):
            raise SonarError("sonar_duplications_unavailable")
        duplications[entry["path"]] = details

    if client.latest_analysis(project_key) != analysis_id:
        raise SonarError("sonar_analysis_changed")
    return {
        "components": components, "issues": issues, "hotspots": hotspots,
        "measures": measures, "duplications": duplications,
    }


def _invoke_scanner(executable, directory, environment, timeout):
    try:
        process = subprocess.Popen(
            [executable], cwd=directory, env=environment,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=os.name != "nt",
        )
    except OSError:
        raise SonarError("sonar_scanner_start_failed") from None

    try:
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        # The Scanner launcher can have a Java child. Stop that tree, too.
        if os.name == "nt":
            try:
                taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"], timeout=5,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    check=True,
                )
            except (KeyError, OSError, subprocess.SubprocessError):
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
                raise SonarError("sonar_scanner_cleanup_unconfirmed") from None
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait(timeout=5)
        raise SonarError("sonar_scanner_timeout") from None


def _scan(executable, project_key, host_url, token, source_root, source_files, deadline, state):
    environment = {key: value for key, value in os.environ.items() if key.upper() in _SCANNER_ENVIRONMENT}
    environment.update(SONAR_TOKEN=token, SONAR_HOST_URL=host_url)
    with TemporaryDirectory(prefix="static-sonar-") as folder:
        temporary = Path(folder)
        sources = temporary / "sources"
        sources.mkdir()
        for path in source_files:
            target = sources / path.relative_to(source_root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        (sources / "sonar-project.properties").write_text(
            f"sonar.projectKey={project_key}\n" + _PROPERTIES,
            encoding="ascii",
        )
        task_file = temporary / "scanner-work" / "report-task.txt"
        try:
            exit_code = _invoke_scanner(executable, sources, environment, _remaining(deadline))
        except subprocess.TimeoutExpired:
            raise SonarError("sonar_scanner_cleanup_unconfirmed") from None
        finally:
            if task_file.is_file():
                for line in task_file.read_text(encoding="utf-8", errors="replace").splitlines():
                    name, _, value = line.partition("=")
                    if name == "ceTaskId" and _ID.fullmatch(value) and token not in value:
                        state["ce_task_id"] = value
                        break
        state["scanner_exit_code"] = exit_code
        if exit_code != 0:
            raise SonarError("sonar_scanner_failed")
        if "ce_task_id" not in state:
            raise SonarError("sonar_ce_task_unavailable")


def _wait_for_analysis(client, project_key, task_id):
    while True:
        task = client.request("/api/ce/task", id=task_id).get("task")
        if not isinstance(task, dict) or task.get("id") != task_id or task.get("componentKey") != project_key:
            raise SonarError("sonar_ce_task_mismatch")
        status = task.get("status")
        if status == "SUCCESS":
            analysis_id = task.get("analysisId")
            if not isinstance(analysis_id, str) or not _ID.fullmatch(analysis_id):
                raise SonarError("sonar_analysis_id_unavailable")
            return analysis_id
        if status not in {"PENDING", "IN_PROGRESS"}:
            raise SonarError("sonar_ce_failed")
        time.sleep(min(1.0, _remaining(client.deadline)))


def _write_result(output, state, token):
    report = output / "sonar.json"
    try:
        content = json.dumps(state, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    except ValueError:
        state = {key: state[key] for key in ("project_key", "ce_task_id", "analysis_id") if key in state}
        state.update(state="undetermined", reason="sonar_api_response_invalid")
        content = json.dumps(state, indent=2) + "\n"
    if token and token in content:
        state = {"state": "undetermined", "reason": "sonar_response_contained_credentials"}
        content = json.dumps(state, indent=2) + "\n"

    temporary = None
    try:
        with NamedTemporaryFile(mode="w", prefix=".sonar-", dir=output, encoding="utf-8",
                                newline="\n", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.replace(report)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {key: value for key, value in state.items()
            if key in {"state", "reason", "project_key", "ce_task_id", "analysis_id", "scanner_exit_code"}} | {
        "raw_file": report.name,
    }


def run_sonar(view_root: Path, output: Path, *, scanner: str, project_key: str,
              host_url: str, token: str, timeout: float) -> dict:
    """Scan a prepared Python source tree using a pre-existing SonarQube project.

    The caller provides a Scanner executable and a token with Execute Analysis
    and Browse permissions for the dedicated project. Raw results are saved
    after checking that the same analysis is current throughout the export.
    """
    state = {"state": "undetermined"}
    source_root = Path(view_root).resolve()
    output = Path(output)
    try:
        if not source_root.is_dir():
            raise SonarError("sonar_source_unavailable")

        files = sorted(
            path for path in source_root.rglob("*")
            if path.suffix.lower() == ".py" and path.is_file()
        )
        if not files:
            state.update(state="not_applicable", reason="no_python_sources")
        else:
            if any(path.resolve() != path for path in files):
                raise SonarError("sonar_source_contains_links")
            if (not _PROJECT_KEY.fullmatch(project_key) or project_key.isdigit()
                    or not _TOKEN.fullmatch(token) or not math.isfinite(timeout) or timeout <= 0):
                raise SonarError("sonar_configuration_invalid")
            origin = urlsplit(host_url)
            if (origin.scheme not in {"http", "https"} or not origin.hostname or origin.username is not None
                    or origin.query or origin.fragment or "\\" in host_url or any(c.isspace() for c in host_url)
                    or origin.port == 0):
                raise SonarError("sonar_host_invalid")
            host_url = host_url.rstrip("/")
            executable = shutil.which(scanner) if scanner else None
            if not executable:
                raise SonarError("sonar_scanner_unavailable")
            executable = str(Path(executable).resolve())
            if os.name == "nt" and Path(executable).suffix.lower() in {".bat", ".cmd"} and any(
                character in executable for character in '&|<>%^!"\r\n'
            ):
                raise SonarError("sonar_scanner_path_invalid")

            state["project_key"] = project_key
            deadline = time.monotonic() + timeout
            client = _SonarClient(host_url, token, deadline)
            project = client.request("/api/components/show", component=project_key).get("component")
            if (not isinstance(project, dict) or project.get("key") != project_key
                    or project.get("qualifier") != "TRK"):
                raise SonarError("sonar_project_unavailable")

            _scan(executable, project_key, host_url, token, source_root, files, deadline, state)
            analysis_id = _wait_for_analysis(client, project_key, state["ce_task_id"])
            state["analysis_id"] = analysis_id
            paths = [path.relative_to(source_root).as_posix() for path in files]
            state.update(_export_analysis(client, project_key, analysis_id, sorted(paths)))
            state["state"] = "valid"
    except SonarError as error:
        state["reason"] = str(error)
    except (OSError, UnicodeError, ValueError, TypeError):
        state["reason"] = "sonar_execution_or_response_error"

    return _write_result(output, state, token)
