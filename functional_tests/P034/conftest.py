"""Capture independent input evidence before every P034 functional call."""
import pytest
from functional_tests.P034.reference import CURRENT_INPUT, captured_solve


@pytest.fixture(autouse=True)
def original_input_evidence():
    token = CURRENT_INPUT.set(None)
    yield
    CURRENT_INPUT.reset(token)


@pytest.fixture
def solve(solve):
    return captured_solve(solve)


@pytest.fixture
def solve_with_run_observer(solve_with_run_observer):
    return captured_solve(solve_with_run_observer)
