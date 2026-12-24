"""Common pytest fixtures for a receiver-supplied subject factory.

The receiver provides a pytest fixture named subject_factory. Its value takes
(task_id, workdir) and returns a context manager yielding a callable with
the signature invoke(entrypoint, input_data, **kwargs). Preserve native Python
values, including NaN and infinity in invalid-input probes. Only a ValueError
from the subject should escape invoke as ValueError. Report transport or
serialization failures as RuntimeError. For P034, an observer must receive the subject's
events synchronously. Reopening a context means using fresh subject state in
the same workspace.
"""
from contextlib import contextmanager
from pathlib import Path

import pytest

from functional_tests.shared.client import SubjectSession, bind_entrypoint
from functional_tests.shared.records import FAILURES

TEST_DIRECTORY = Path(__file__).parent


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    if not item.path.is_relative_to(TEST_DIRECTORY):
        return (yield)
    failures = []
    token = FAILURES.set(failures)
    try:
        result = yield
    finally:
        FAILURES.reset(token)
    if failures:
        pytest.fail("\n".join(failures), pytrace=False)
    return result


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def subject_session(request, subject_factory, workdir):
    task_id = request.path.parent.name
    capture = request.getfixturevalue("capfdbinary") if task_id == "P025" else None
    session = SubjectSession(subject_factory, task_id, workdir, capture=capture)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def solve(subject_session):
    return bind_entrypoint(subject_session, "solve")


@pytest.fixture
def independent_solve(request, subject_factory, monkeypatch):
    @contextmanager
    def fresh(directory):
        directory.mkdir()
        with monkeypatch.context() as nested:
            nested.chdir(directory)
            session = SubjectSession(subject_factory, request.path.parent.name, directory)
            try:
                yield bind_entrypoint(session, "solve")
            finally:
                session.close()

    return fresh


@pytest.fixture
def check_invariants(subject_session):
    return bind_entrypoint(subject_session, "check_invariants")


@pytest.fixture
def compare_versions(subject_session):
    return bind_entrypoint(subject_session, "compare_versions")


@pytest.fixture
def solve_with_run_observer(subject_session):
    return bind_entrypoint(subject_session, "solve_with_run_observer")
