"""Frozen performance workloads, independent of the subject runner.

Import a task's profile module and build a fixture in a fresh working
directory using seed(task). Pass fixture.metadata itself to the checker.
Run fixture.preparation_calls, fixture.calls, and checker.verification_calls()
in order. Validate each phase before iterating the next. Pair each call with
exactly one output and use check_result for every pair. At least one measurement
is required. Call checker.finish() after the final check. Keep fixture
creation, preparation, and validation outside the timed solve call. The
original protocol uses one warm-up and five measured trials per workload.

For P038's serialization workload, validate_report is outside the clock
and only encode_report is measured. For memory workloads observe the peak
private commit of a fresh measurement process before result encoding.
"""
from .shared.catalog import profiles, seed
from .shared.checks import IMMUTABLE_INPUTS, check_result
from .shared.jsonutil import encode_report, validate_json as validate_report

__all__ = ["IMMUTABLE_INPUTS", "check_result", "encode_report", "profiles", "seed", "validate_report"]
