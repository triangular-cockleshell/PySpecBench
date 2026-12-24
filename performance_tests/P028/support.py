"""Trusted utilities for the P028--P040 performance profiles.

Only frozen fixtures and returned JSON are inspected. Subject packages are never
imported by these checkers.
"""
from pathlib import Path
from performance_tests.shared.checks import validate_output
from performance_tests.shared.profile import BaseChecker, require, equal


class Checked(BaseChecker):
    def __init__(self, task, directory, metadata, expected_calls=1):
        self.task = task
        self.directory = Path(directory)
        self.metadata = metadata
        self.expected_calls = expected_calls
        self.seen = 0
        self.prepared = 0
        self.verified = 0

    def accept(self, index, input_data, result):
        require(type(index) is int and index == self.seen, 'Missing, duplicate or out-of-order measured result')
        validate_output(self.task, result, input_data, self.directory)
        self.seen += 1

    def prepare_accept(self, index, input_data, result):
        require(type(index) is int and index == self.prepared, 'Preparation result order differs')
        validate_output(self.task, result, input_data, self.directory)
        self.prepared += 1

    def finish(self):
        equal(self.seen, self.expected_calls, 'Not all planned measured calls were checked')


def positive(size):
    require(type(size) is int and size > 0, 'Fixture size must be a positive integer')
    return size
