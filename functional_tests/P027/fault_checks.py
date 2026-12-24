"""Trusted physical evidence for the documented P027 v2.1 inspection API."""
from __future__ import annotations
import hashlib
import os
import pathlib
import zlib

from functional_tests.shared.case_runner import subject_path
from functional_tests.shared.client import HarnessError
from functional_tests.shared.artifacts import read_subject_path
from functional_tests.shared.jsonutil import json_equal

ALGORITHMS = {"sha256": 32, "crc32": 4, "xxh64": 8, "xxh3_64": 8, "xxh3_128": 16}
ENCODINGS = {"raw_big_endian", "raw_little_endian", "hex_lower", "hex_upper"}

def record_descriptor_view(value):
    """Only documented physical identity; report extensions are not file bytes."""
    checksum=value["checksum"]
    return {"offset":value["offset"],"length":value["length"],"checksum":{
        **{k:checksum[k] for k in ("algorithm","encoding","offset","length")},
        "covered_ranges":[{k:r[k] for k in ("offset","length")} for r in checksum["covered_ranges"]]}}


def encoded_digest(data, algorithm, encoding):
    assert algorithm in ALGORITHMS, "unsupported record-checksum algorithm"
    assert encoding in ENCODINGS, "unsupported record-checksum encoding"
    if algorithm == "sha256":
        digest = hashlib.sha256(data).digest()
    elif algorithm == "crc32":
        digest = (zlib.crc32(data) & 0xffffffff).to_bytes(4, "big")
    else:
        import xxhash
        digest = getattr(xxhash, algorithm)(data, seed=0).digest()
    if encoding == "raw_big_endian": return digest
    if encoding == "raw_little_endian": return digest[::-1]
    if encoding == "hex_lower": return digest.hex().encode("ascii")
    return digest.hex().upper().encode("ascii")


def _integer(value, minimum=0):
    assert type(value) is int and value >= minimum, "byte positions/counts must be integers, not booleans"
    return value


def read_bytes(path):
    try:
        return pathlib.Path(path).read_bytes()
    except OSError as error:
        raise HarnessError("Trusted physical evidence could not be read: " + str(error)) from error


def inspect_layout(storage, directory, stats=None):
    """Prove all fault preconditions from actual files and independently computed digests.

    A wrong descriptor is an implementation assertion failure. Filesystem failures
    after the descriptor has selected a real controlled file are harness errors.
    """
    assert type(storage) is dict and type(storage.get("segments")) is list
    directory = pathlib.Path(directory)
    names = [s["path"] for s in storage["segments"]]
    assert names == sorted(names) and len(names) == len(set(names)), "inspection paths must be unique and sorted"
    if stats is not None:
        assert names == [s["path"] for s in stats["segments"]], "inspection must describe exactly the active stats segments"
        assert stats["total_records"] == sum(len(s["records"]) for s in storage["segments"])
    evidence = []
    for segment in storage["segments"]:
        name = segment["path"]
        assert type(name) is str and name and pathlib.PureWindowsPath(name).name == name and "/" not in name, "inspection segment must be a bare filename"
        path = subject_path(directory, name)
        assert path.is_file(), "reported active segment does not exist"
        try:
            data = path.read_bytes()
        except OSError as error:
            raise AssertionError("reported active segment is not readable: " + str(error)) from error
        assert _integer(segment["bytes"]) == len(data), "reported segment bytes differ from actual file"
        if stats is not None:
            reported = next(s for s in stats["segments"] if s["path"] == name)
            assert reported["bytes"] == len(data) and reported["records"] == len(segment["records"])
        previous_end = 0
        for record in segment["records"]:
            start = _integer(record["offset"])
            end = start + _integer(record["length"], 2)
            assert previous_end <= start and end <= len(data), "physical records overlap or exceed the file"
            previous_end = end
            checksum = record["checksum"]
            algorithm, encoding = checksum["algorithm"], checksum["encoding"]
            assert algorithm in ALGORITHMS and encoding in ENCODINGS
            expected_length = ALGORITHMS[algorithm] * (2 if encoding.startswith("hex_") else 1)
            checksum_start = _integer(checksum["offset"])
            checksum_end = checksum_start + _integer(checksum["length"], 1)
            assert checksum_end - checksum_start == expected_length, "checksum field has the wrong encoded length"
            assert start <= checksum_start < checksum_end <= end, "checksum field is outside its record"
            ranges = checksum["covered_ranges"]
            assert type(ranges) is list and ranges, "the digest must cover real record bytes"
            cursor = start
            parts = []
            for item in ranges:
                offset = _integer(item["offset"])
                length = _integer(item["length"], 1)
                if cursor == checksum_start: cursor = checksum_end
                assert offset == cursor, "checksum coverage must exactly partition the entire record minus its field"
                limit = offset + length
                assert limit <= end and (limit <= checksum_start or offset >= checksum_end), "coverage overlaps checksum or exceeds record"
                parts.append(data[offset:limit])
                cursor = limit
            if cursor == checksum_start: cursor = checksum_end
            assert cursor == end, "checksum coverage omits record payload/framing bytes"
            expected = encoded_digest(b"".join(parts), algorithm, encoding)
            assert data[checksum_start:checksum_end] == expected, "inspection checksum is not the independently computed on-disk digest"
            evidence.append({"path": path, "data": data, "record": record})
        if segment["records"]:
            assert previous_end == len(data), "final record must end at its active segment file end"
    return evidence


def change_checksum(evidence):
    """Change one valid digest byte while preserving every framing/payload byte."""
    original = evidence["data"]
    checksum = evidence["record"]["checksum"]
    offset = checksum["offset"]
    changed = bytearray(original)
    if checksum["encoding"].startswith("hex_"):
        # An XOR could produce an invalid hex digit and test parsing instead of integrity.
        changed[offset] = ord("1") if changed[offset] == ord("0") else ord("0")
    else:
        changed[offset] ^= 1
    result = bytes(changed)
    assert len(result) == len(original) and result[offset] != original[offset]
    assert result[:offset] == original[:offset] and result[offset+1:] == original[offset+1:]
    if checksum["encoding"].startswith("hex_"):
        field = result[offset:offset+checksum["length"]].decode("ascii")
        assert len(bytes.fromhex(field)) == ALGORITHMS[checksum["algorithm"]]
        assert field == (field.lower() if checksum["encoding"] == "hex_lower" else field.upper())
    return result


def write_fault(path, data):
    try:
        with pathlib.Path(path).open("wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
    except OSError as error:
        raise HarnessError("Trusted fault could not be written: " + str(error)) from error
    if read_bytes(path) != data:
        raise HarnessError("Trusted fault write did not persist its exact bytes")


def tree_bytes(directory):
    """Read only an evaluator-owned tree; expose ordinary inspection side effects."""
    directory = pathlib.Path(directory)
    result = {}
    for path in directory.rglob("*"):
        assert not path.is_symlink() and not (hasattr(path, 'is_junction') and path.is_junction()), "store tree contains a reparse escape"
        if path.is_file(): result[path.relative_to(directory).as_posix()] = read_bytes(path)
    return result


def verify_fault_tree(directory, expected):
    if tree_bytes(directory) != expected:
        raise HarnessError("Trusted fault construction changed unexpected store bytes")


def locate_added_record(before, after):
    identities = {(str(e["path"]), e["record"]["offset"]) for e in before}
    added = [e for e in after if (str(e["path"]), e["record"]["offset"]) not in identities]
    assert len(added) == 1, "one final put/delete/batch_put must append exactly one physical record"
    record = added[0]["record"]
    assert record["offset"] + record["length"] == len(added[0]["data"]), "new final mutation is not the physical tail"
    for old in before:
        current = next((e for e in after if str(e["path"]) == str(old["path"]) and e["record"]["offset"] == old["record"]["offset"]), None)
        assert current is not None, "append discarded a preceding physical record"
        start, length = old["record"]["offset"], old["record"]["length"]
        assert json_equal(record_descriptor_view(current["record"]),record_descriptor_view(old["record"])) and current["data"][start:start+length] == old["data"][start:start+length], "append changed its complete prefix"
    return added[0]
