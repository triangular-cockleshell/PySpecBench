"""Functional v2 requirements; no timing threshold or generated-project selftest."""
import copy
import pathlib
import pytest
from functional_tests.shared.case_runner import load_cases
from functional_tests.shared.jsonutil import json_equal
from functional_tests.P026.checks import check_token, sign
from functional_tests.shared.records import RequirementNotObserved, observe

CASES = load_cases(pathlib.Path(__file__).parent / "cases/public_cases.json") + load_cases(pathlib.Path(__file__).parent / "cases/hidden_cases.json")
FRS = ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-06', 'FR-07', 'FR-08', 'FR-09', 'FR-10']

@pytest.mark.parametrize("fr", FRS, ids=FRS)
def test_requirement_cases(solve, workdir, fr):
    selected = [c for c in CASES if fr in c.get("requirements", []) or any(fr in d.get("requirements", []) for d in c.get("checks", []))]
    assert selected, "No concrete requirement vector: " + fr
    for index, case in enumerate(selected):
        inp = copy.deepcopy(case["input"])
        if case.get("expect_error"):
            with pytest.raises(ValueError) as exc:
                solve(inp)
            assert str(exc.value)
            for token in case.get("error_contains", []): assert token.lower() in str(exc.value).lower()
        else:
            actual = solve(inp)
            check_token(actual, inp, workdir, {"fr": fr})

@pytest.mark.parametrize("case", [c for c in CASES if not c.get("expect_error")], ids=lambda c:c["name"])
def test_equivalent_inputs_repeat(solve,workdir,case):
    first = copy.deepcopy(case["input"])
    second = copy.deepcopy(case["input"])
    assert json_equal(solve(first), solve(second))

@pytest.mark.parametrize("fr",["FR-03","FR-08","FR-09"],ids=["FR-03","FR-08","FR-09"])
def test_representation_and_per_call_replay(solve,workdir,fr):
    import base64
    claims={"sub":"u","iss":"i","issued_at":"2026-01-01T00:00:00Z","expires_at":"2026-01-02T00:00:00Z","not_before":"2026-01-01T00:00:00Z","jti":"j"}
    issue={"operation":"issue","keys":{"k":"secret"},"issue_kid":"k","payload":{"b":2,"a":1},"claims":claims}
    token=solve(issue)["token"]
    if fr=="FR-03":
        reordered=copy.deepcopy(issue);reordered["payload"]={"a":1,"b":2};assert solve(reordered)["token"]==token
        changed=copy.deepcopy(issue);changed["payload"]["a"]=1.0;assert solve(changed)["token"]!=token
        return
    request={"operation":"validate","keys":issue["keys"],"token":token,"clock":"2026-01-01T12:00:00Z"}
    if fr=="FR-08":
        assert solve(request)["valid"] is True
        seeded=dict(request,used_jtis=["j"]);assert solve(seeded)["error"]["code"]=="jti_reused"
        assert solve(request)["valid"] is True
        return
    parts=token.split(".");digest=base64.urlsafe_b64decode(parts[2]+"="*((-len(parts[2]))%4))
    for position in (0,15,31):
        altered=bytearray(digest);altered[position]^=1
        sig=base64.urlsafe_b64encode(altered).decode().rstrip("=")
        assert solve(dict(request,token=".".join(parts[:2]+[sig])))["error"]["code"]=="bad_signature"


# The instants are one microsecond apart. The expected verdicts are hand-worked
# from the decimal boundaries, independently of the reference time arithmetic.
DECIMAL_SKEW_VECTORS = (
    pytest.param("10.099999", 0.1, None, id="expiry-before"),
    pytest.param("10.100000", 0.1, "expired", id="expiry-equal"),
    pytest.param("10.100001", 0.1, "expired", id="expiry-after"),
    pytest.param("00.699999", 0.3, "not_yet_valid", id="not-before-before"),
    pytest.param("00.700000", 0.3, None, id="not-before-equal"),
    pytest.param("00.700001", 0.3, None, id="not-before-after"),
)


@pytest.mark.parametrize("clock_seconds,skew,error_code", DECIMAL_SKEW_VECTORS)
def test_exact_decimal_skew_boundary(solve, clock_seconds, skew, error_code):
    claims = {
        "sub": "subject", "iss": "issuer", "jti": "boundary-test",
        "issued_at": "2026-01-01T00:00:00Z",
        "not_before": "2026-01-01T00:00:01Z",
        "expires_at": "2026-01-01T00:00:10Z",
    }
    secret = "boundary-vector-secret"
    token = sign({"alg": "HS256", "kid": "k"}, {"claims": claims, "data": {}}, secret)
    verdict = solve({
        "operation": "validate", "keys": {"k": secret}, "token": token,
        "clock": f"2026-01-01T00:00:{clock_seconds}Z",
        "clock_skew_seconds": skew, "used_jtis": [],
    })

    def check_time_verdict():
        returned = verdict["error"]
        actual_code = returned["code"] if returned is not None else None
        if actual_code not in (None, "expired", "not_yet_valid"):
            raise RequirementNotObserved(f"Token rejected with {actual_code}; no temporal verdict available")
        assert verdict["valid"] is (error_code is None)
        assert actual_code == error_code

    failure = observe("adjusted_time_boundary", check_time_verdict, ["FR-06"])
    assert failure is None, failure
