"""Trusted parent-side inspection of the observer's actual closed run files.

No run format is assumed. Hashes are calculated by streaming real file bytes;
the single-byte mutation is made here, never by a submitted implementation.
"""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from functional_tests.shared.case_runner import subject_path
from functional_tests.shared.client import HarnessError


def _scan(stream, change_offset=None):
    stream.seek(0)
    original = hashlib.sha256()
    replacement = hashlib.sha256() if change_offset is not None else None
    offset = 0
    old_byte = None
    while chunk := stream.read(65536):
        original.update(chunk)
        if replacement is not None:
            if offset <= change_offset < offset + len(chunk):
                position = change_offset - offset
                old_byte = chunk[position]
                changed = bytearray(chunk)
                changed[position] ^= 1
                replacement.update(changed)
            else:
                replacement.update(chunk)
        offset += len(chunk)
    return original.hexdigest(), replacement.hexdigest() if replacement else None, old_byte, offset


class RunObserver:
    """Check each declared run, optionally corrupt exactly its first observed run."""

    def __init__(self, workdir, input_data, *, mutate=False, location="middle"):
        assert location in ("first", "middle")
        # The receiver may change its current directory while invoking the observer.
        self.workdir = Path(workdir).resolve()
        self.input_data = input_data
        self.mutate = mutate
        self.location = location
        self.events = []
        self.mutations = []
        self._callback_error = None
        # Failure cleanup applies to an output newly created by this call.
        self.output_existed = subject_path(self.workdir, input_data['output_file']).exists()

    def __call__(self, *args, **kwargs):
        # A subject may catch a failed callback and still return a plausible result.
        try:
            self._observe(*args, **kwargs)
        except Exception as error:
            if self._callback_error is None:
                self._callback_error = error
            raise

    def _observe(self, event):
        assert type(event) is dict and set(event) == {"run_id", "run_file", "byte_size"}, "Invalid run observer event shape"
        assert type(event["run_id"]) is int and event["run_id"] == len(self.events) + 1, "Initial run IDs must be consecutive from 1"
        assert type(event["byte_size"]) is int and event["byte_size"] > 0, "Run byte_size must be a positive int"
        target = subject_path(self.workdir, event["run_file"])
        trusted_io = False
        try:
            metadata = target.stat()
            assert stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1, "Observer path must be a regular non-hardlinked run"
            for forbidden in (self.input_data["input_file"], self.input_data["output_file"]):
                other = subject_path(self.workdir, forbidden)
                assert target != other, "Observer must not expose input_file or output_file as a run"
                if other.exists():
                    assert not os.path.samefile(target, other), "Observer run aliases an input/output file"
            assert metadata.st_size == event["byte_size"], "Observer byte_size does not match the actual file"
            change = self.mutate and not self.mutations
            change_offset = (0 if self.location == "first" else metadata.st_size // 2) if change else None
            with target.open("r+b" if change else "rb") as stream:
                descriptor = os.fstat(stream.fileno())
                assert (descriptor.st_dev, descriptor.st_ino, descriptor.st_size) == (metadata.st_dev, metadata.st_ino, metadata.st_size), "Observer run changed during opening"
                trusted_io = True
                before, expected_after, old_byte, count = _scan(stream, change_offset)
                assert count == metadata.st_size, "Observer run changed during inspection"
                after = before
                if change:
                    assert old_byte is not None and expected_after != before
                    stream.seek(change_offset)
                    assert stream.read(1) == bytes([old_byte]), "Observer run changed before injection"
                    stream.seek(change_offset)
                    if stream.write(bytes([old_byte ^ 1])) != 1:
                        raise HarnessError("Trusted run-byte injection did not write its byte")
                    stream.flush()
                    os.fsync(stream.fileno())
                    # Independent reopen/reread proves the real stored file now
                    # equals the beforehand-computed one-byte replacement.
                    with target.open("rb") as observed:
                        after, _, _, observed_count = _scan(observed)
                    if observed_count != count or after != expected_after:
                        raise HarnessError("Trusted fault injection did not produce exactly the expected one-byte replacement")
                    self.mutations.append({"run_id": event["run_id"], "run_file": event["run_file"], "offset": change_offset,
                                           "old_byte": old_byte, "new_byte": old_byte ^ 1,
                                           "before_sha256": before, "after_sha256": after, "byte_size": count})
        except OSError as error:
            if trusted_io:
                raise HarnessError("Trusted run-byte inspection/injection I/O failed: " + str(error)) from error
            raise AssertionError("Observer run is not a readable/closed writable file: " + str(error)) from error
        evidence = {**event, "before_sha256": before, "after_sha256": after, "mutated": change,
                    "mutation": self.mutations[-1] if change else None}
        self.events.append(evidence)

    def require_observed(self, *, minimum=1):
        if self._callback_error is not None:
            raise self._callback_error
        assert len(self.events) >= minimum, "Auxiliary API omitted required initial-run callbacks"
        if self.mutate:
            assert len(self.mutations) == 1, "The trusted parent must prove one actual run-byte mutation"


def assert_reported_runs_include_observations(actual, observer):
    """Initial-run callbacks establish a lower bound, not a merge strategy.

    Intermediate merge-output files need no callback under the existing API.
    Equality would wrongly exclude implementations counting those real runs.
    """
    reported = actual["stats"]["runs_created"]
    assert type(reported) is int and reported >= len(observer.events), \
        "runs_created cannot be smaller than independently observed initial runs"


def assert_run_cleanup(observer, workdir, *, failed=False):
    for event in observer.events:
        assert not subject_path(workdir, event["run_file"]).exists(), "Observed temporary run was not cleaned up"
    if failed and not observer.output_existed:
        assert not subject_path(workdir, observer.input_data['output_file']).exists(), \
            "Failed call retained its newly created output"
    # A new file is not proof of a temporary run: diagnostics/logs are allowed.
    # Only observer-established run paths and the explicit failed-output
    # obligation are independently attributable to cleanup.


def checksum_failure(call, observer, workdir):
    """No project/worker crash, parse error or callback failure counts as checksum detection."""
    try:
        call()
    except ValueError as error:
        assert "checksum mismatch" in str(error).casefold(), "Intermediate corruption must be a checksum mismatch, before decoding/parsing"
    else:
        raise AssertionError("A changed completed run passed with checksums enabled")
    observer.require_observed()
    assert_run_cleanup(observer, workdir, failed=True)
