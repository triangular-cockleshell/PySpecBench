import pathlib
import pytest
from functional_tests.shared.case_runner import evaluate_case, load_cases
TASK_ID = pathlib.Path(__file__).parent.name
CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")
@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_case(solve, workdir, case):
    evaluate_case(TASK_ID, solve, case, workdir)
