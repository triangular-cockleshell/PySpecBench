"""Test-side subject connection and output contract assertions."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from copy import deepcopy
from importlib import import_module
from io import StringIO

from .jsonutil import validate_json

IMMUTABLE_TASKS = {"P014", "P015", "P022", "P025", "P036", "P038"}


def input_signature(value):
    """Compare input types and order, including deliberately invalid inputs."""
    kind = type(value)
    if kind is dict:
        return kind, tuple((input_signature(key), input_signature(child))
                           for key, child in value.items())
    if kind in (list, tuple):
        return kind, tuple(input_signature(child) for child in value)
    if kind is float:
        return kind, repr(value)
    if kind in (str, int, bool, type(None)):
        return kind, value
    raise TypeError(f"Unsupported test input type: {kind.__name__}")


def assert_input_unchanged(input_data, original):
    try:
        actual = input_signature(input_data)
    except (TypeError, RecursionError) as error:
        raise SubjectFailure("The subject changed the input to an unsupported value") from error
    if actual != original:
        raise SubjectFailure("The subject changed its input")


class HarnessError(RuntimeError):
    """A fixture or checker failed while preparing or observing a test."""


class SubjectFailure(AssertionError):
    """The subject output failed a test assertion."""


class SubjectValueError(ValueError):
    """The subject rejected an input."""


class SubjectSession:
    """Open the receiver's subject context on first use and after each close."""

    def __init__(self, factory, task_id, workdir, *, capture=None):
        self.factory = factory
        self.task_id = task_id
        self.workdir = workdir
        self.capture = capture
        self.resources = ExitStack()
        self.invoke = None

    def call(self, entrypoint, input_data, **kwargs):
        if self.invoke is None:
            try:
                self.invoke = self.resources.enter_context(self.factory(self.task_id, self.workdir))
            except ValueError as error:
                # Setup failures cannot satisfy a test expecting rejection by the subject.
                raise HarnessError(f"Could not open the {self.task_id} subject: {error}") from error
        input_copy = deepcopy(input_data)
        original = input_signature(input_copy) if self.task_id in IMMUTABLE_TASKS else None
        with ExitStack() as call_scope:
            if self.capture is not None:
                # Discard setup output before checking the subject call, including FD writes.
                self.capture.readouterr()
            elif self.task_id == "P025":
                standard_output, standard_error = StringIO(), StringIO()
                call_scope.enter_context(redirect_stdout(standard_output))
                call_scope.enter_context(redirect_stderr(standard_error))
            try:
                result = self.invoke(entrypoint, input_copy, **kwargs)
            except ValueError as error:
                raise SubjectValueError(str(error)) from error
            finally:
                if original is not None:
                    assert_input_unchanged(input_copy, original)
                if self.task_id == "P025":
                    stdout, stderr = (self.capture.readouterr() if self.capture is not None
                                      else (standard_output.getvalue(), standard_error.getvalue()))
                    if stdout or stderr:
                        raise SubjectFailure("P025 requires empty stdout and stderr")
        try:
            validate_json(result)
        except (ValueError, RecursionError) as error:
            raise SubjectFailure(f"Invalid JSON output: {error}") from error
        return result

    def close(self):
        self.invoke = None
        self.resources.close()


def bind_entrypoint(session, operation):
    """Bind a specified subject entry point to its test-side output checker."""
    def invoke(input_data, observer=None):
        if observer is not None and operation != "solve_with_run_observer":
            raise HarnessError("The observer belongs to solve_with_run_observer")
        kwargs = {"observer": observer} if operation == "solve_with_run_observer" else {}
        actual = session.call(operation, input_data, **kwargs)

        if operation in ("solve", "solve_with_run_observer"):
            from .records import note_failure

            contract = import_module(f"functional_tests.{session.task_id}.contracts")
            shape_validator = getattr(contract, "validate_structure", None)
            try:
                (shape_validator or contract.validate_output)(actual, input_data, session.workdir)
                if shape_validator is not None:
                    try:
                        contract.validate_output(actual, input_data, session.workdir)
                    except AssertionError as error:
                        note_failure("Public output contract", str(error))
            except (AssertionError, KeyError, TypeError, IndexError) as error:
                raise SubjectFailure(f"Output contract: {error}") from error
            except ValueError as error:
                raise HarnessError(f"Test output checker failed: {error}") from error
        elif operation == "compare_versions":
            assert type(actual) is dict, "compare_versions must return an object"
            assert type(actual.get("ordering")) is int and actual["ordering"] in (-1, 0, 1)
        elif operation == "check_invariants":
            assert type(actual) is dict and type(actual.get("violations")) is list
        return actual

    return invoke
