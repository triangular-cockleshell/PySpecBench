"""Parent-only original-input evidence for functional sorting checks.

The submitted implementation never receives this evidence. References are
captured before each call; no checker may rebuild its answer from a file that
the subject has already been allowed to modify.
"""
from __future__ import annotations

import copy
import stat
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from functional_tests.shared.case_runner import safe_path
from functional_tests.shared.client import HarnessError


@dataclass(frozen=True)
class InputReference:
    workdir: Path
    input_data: dict
    raw: bytes | None


CURRENT_INPUT = ContextVar('p034_original_input', default=None)


def capture_input(input_data, workdir):
    """Capture bytes, without pre-empting a subject's invalid-input error.

    A missing/non-file/invalid input remains a valid negative test. Unexpected
    fixture observation errors are evaluator failures, rather than subject
    failures or permission to fall back to a post-call file.
    """
    reference = None
    if type(input_data) is dict and type(input_data.get('input_file')) is str:
        root = Path(workdir).resolve()
        try:
            target = safe_path(root, input_data['input_file'])
        except ValueError:
            raw = None
        else:
            try:
                raw = target.read_bytes() if stat.S_ISREG(target.stat().st_mode) else None
            except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
                raw = None
            except OSError as error:
                raise HarnessError('Trusted original sorting input cannot be read: ' + str(error)) from error
        reference = InputReference(root, copy.deepcopy(input_data), raw)
    CURRENT_INPUT.set(reference)
    return reference


def original_input(input_data, workdir):
    reference = CURRENT_INPUT.get()
    if reference is None or reference.workdir != Path(workdir).resolve():
        raise HarnessError('Sorting oracle requires input evidence captured before the subject call')
    # Input mutation is not itself a scored error. Always use the saved schema,
    # options and bytes rather than the possibly changed input object/file.
    if reference.input_data.get('input_file') != input_data.get('input_file'):
        raise HarnessError('Sorting input evidence belongs to a different workload')
    assert reference.raw is not None, 'Successful sort had no readable original input file'
    return reference.input_data, reference.raw


def captured_solve(solve, workdir=None):
    """Wrap both public sorting interfaces for tests and trusted mock projects."""
    def call(input_data, *args, **kwargs):
        capture_input(input_data, Path.cwd() if workdir is None else workdir)
        return solve(input_data, *args, **kwargs)
    return call
