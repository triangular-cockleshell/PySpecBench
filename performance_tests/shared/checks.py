"""Validate workload results without controlling how a subject runs."""
from importlib import import_module

from .profile import BaseChecker, require


# These tasks use their earlier frozen performance contracts.
FROZEN_CONTRACT_TASKS = {
    "P002", "P003", "P004", "P005", "P006", "P008", "P009", "P010",
    "P011", "P012", "P014", "P030", "P032",
}
IMMUTABLE_INPUTS = {"P014", "P015", "P022", "P025", "P036", "P038"}
PHASE_HOOKS = {
    "preparation": "check_preparation",
    "measurement": "check",
    "verification": "check_verification",
}
_UNOBSERVED = object()


def _same_input(before, after):
    """Preserve types and array order while allowing JSON transports to reorder keys."""
    if type(before) is not type(after):
        return False
    if type(before) is dict:
        return len(before) == len(after) and all(
            key in after and _same_input(value, after[key]) for key, value in before.items()
        )
    if type(before) is list:
        return len(before) == len(after) and all(_same_input(a, b) for a, b in zip(before, after))
    if type(before) is float:
        return repr(before) == repr(after)
    return before == after


def validate_output(task, result, input_data, directory):
    """Apply the same output and working-directory contracts as the frozen suite."""
    namespace = "performance_tests" if task in FROZEN_CONTRACT_TASKS else "functional_tests"
    validate = import_module(f"{namespace}.{task}.contracts").validate_output
    if task == "P034":
        # The profile checker owns the full physical-output scan for this task.
        validate(result, input_data, directory, physical=False)
    else:
        validate(result, input_data, directory)


def check_result(task, phase, checker, directory, index, input_data, result, *, input_after=_UNOBSERVED):
    """Check one phase result and advance its task checker outside the clock.

    For IMMUTABLE_INPUTS, take a deep copy before timing and pass it as
    input_data. Pass the post-call value as input_after. Call checker.finish()
    once all three phases are complete.
    """
    hook_name = PHASE_HOOKS[phase]
    hook = getattr(checker, hook_name, None)
    require(callable(hook) and getattr(hook, "__func__", None) is not getattr(BaseChecker, hook_name),
            f"A nonempty {phase} phase requires an explicit checker")
    if task in IMMUTABLE_INPUTS:
        require(input_after is not _UNOBSERVED, "The post-call input is needed for the immutability check")
        require(_same_input(input_data, input_after), "Explicit input immutability violated")
    validate_output(task, result, input_data, directory)
    hook(index, input_data, result)
