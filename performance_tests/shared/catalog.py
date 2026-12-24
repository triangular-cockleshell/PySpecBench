"""Scenario profiles and fixture seeds from the frozen performance suite."""
from copy import deepcopy
from dataclasses import replace
from importlib import import_module


def profiles(task):
    """Return the declared workloads and scale metadata for a task ID."""
    declared = import_module(f"performance_tests.{task}.profile").PROFILES
    if isinstance(declared, dict):
        declared = declared.values()
    normalized = []
    for profile in declared:
        stress = (
            profile.kind == "stress"
            or profile.metadata.get("workload_class") == "stress"
            or profile.id == "pressure"
            or profile.id.endswith("_pressure")
        )
        timeout = 300
        if task in {"P033", "P034"}:
            timeout = 7200 if stress else 1800
        normalized.append(
            replace(profile, kind="stress" if stress else profile.kind, timeout_seconds=timeout,
                    metadata=deepcopy(profile.metadata))
        )
    return tuple(normalized)


def seed(task):
    """Return the original deterministic fixture seed for a task ID."""
    return 730000 + int(task[1:])
