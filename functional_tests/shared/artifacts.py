"""Distinguish required subject artifacts from trusted fixture I/O."""
from pathlib import Path
import stat
from .case_runner import subject_path
from .client import HarnessError


def read_subject_bytes(workdir, name):
    target = subject_path(workdir, name)
    try:
        assert stat.S_ISREG(target.stat().st_mode), f'Required subject artifact is not a regular file: {name}'
        return target.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError) as error:
        raise AssertionError(f'Required subject artifact is missing or not a regular file: {name}') from error
    except OSError as error:
        # An unexplained device/observation failure does not establish that the
        # project failed. Trusted fixture readers keep their own HarnessError.
        raise HarnessError(f'Required artifact observation failed: {name}: {error}') from error


def read_subject_path(path):
    target = Path(path)
    return read_subject_bytes(target.parent, target.name)
