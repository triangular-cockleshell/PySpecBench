"""Run independent checks and report assertions the subject did not satisfy."""
from contextvars import ContextVar

from .client import SubjectValueError

FAILURES = ContextVar("functional_check_failures", default=None)


class RequirementNotObserved(AssertionError):
    """The subject response omitted information needed by a check."""


def note_failure(name, message):
    failure = f"{name}: {message}" if message else name
    failures = FAILURES.get()
    if failures is None:
        raise AssertionError(failure)
    failures.append(failure)


def check(name, function, requirements=()):
    try:
        function()
    except (AssertionError, SubjectValueError) as error:
        return str(error) or name
    return None


def observe(name, function, requirements=()):
    try:
        function()
    except RequirementNotObserved as error:
        note_failure(name, str(error))
    except (AssertionError, SubjectValueError) as error:
        return str(error) or name
    return None
