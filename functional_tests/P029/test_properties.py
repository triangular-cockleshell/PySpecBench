import json
import pathlib

import pytest

from functional_tests.shared.jsonutil import json_equal, assert_matches

from functional_tests.shared.case_runner import load_cases

_PUBLIC_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "public_cases.json")
_HIDDEN_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")

PUBLIC = [c["input"] for c in _PUBLIC_CASES if c.get("expect_error") is None]
HIDDEN = [c["input"] for c in _HIDDEN_CASES if c.get("expect_error") is None]
ALL_INPUTS = PUBLIC + HIDDEN
ERROR_CASES = [c for c in _PUBLIC_CASES + _HIDDEN_CASES if c.get("expect_error")]


def _minor(amount_str):
    if "." in amount_str:
        whole, frac = amount_str.split(".", 1)
        sign = -1 if whole.startswith("-") else 1
        whole = whole.lstrip("-") or "0"
        return sign * (int(whole) * 100 + int(frac.ljust(2, "0")[:2]))
    return int(amount_str) * 100


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(solve, inp):
    assert json_equal(solve(inp), solve(inp))


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P029.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case):
    with pytest.raises(ValueError):
        solve(case["input"])


def test_allocation_sum_invariant(solve):
    cases = [
        ("1.00", 3, "half_up"),
        ("0.10", 3, "half_up"),
        ("0.01", 3, "half_up"),
        ("9.99", 7, "half_even"),
        ("-3.33", 5, "half_up"),
        ("5.00", 1, "half_up"),
    ]
    for amount, parts, rule in cases:
        out = solve(
            {
                "operations": [
                    {"op": "allocate", "amount": {"amount": amount, "currency": "USD"}, "parts": parts, "rule": rule}
                ],
                "currencies": {},
                "default_rule": "half_even",
            }
        )
        allocated = out["results"][0]["parts"]
        assert json_equal(len(allocated), parts)
        assert json_equal(sum((_minor(p['amount']) for p in allocated)), _minor(amount))


def test_serialize_round_trip_exact(solve):
    amounts = ["123.45", "-67.89", "0.00", "99999999.99"]
    for amt in amounts:
        out = solve(
            {
                "operations": [{"op": "serialize", "amount": {"amount": amt, "currency": "EUR"}}],
                "currencies": {},
                "default_rule": "half_even",
            }
        )
        json_value = out["results"][0]["json"]
        assert json_equal(json_value['amount'], amt)
        assert json_equal(json_value['currency'], 'EUR')


def test_addition_commutative(solve):
    base = {"currencies": {}, "default_rule": "half_even"}
    a = solve(
        {
            "operations": [
                {"op": "add", "a": {"amount": "1.50", "currency": "EUR"}, "b": {"amount": "2.75", "currency": "EUR"}}
            ],
            **base,
        }
    )
    b = solve(
        {
            "operations": [
                {"op": "add", "a": {"amount": "2.75", "currency": "EUR"}, "b": {"amount": "1.50", "currency": "EUR"}}
            ],
            **base,
        }
    )
    assert json_equal(a['results'][0]['value'], b['results'][0]['value'])


def test_exact_products_distribute_over_add(solve):
    base = {"currencies": {}, "default_rule": "half_even"}
    direct = solve(
        {
            "operations": [
                {
                    "op": "mul",
                    "amount": {"amount": "4.20", "currency": "EUR"},
                    "scalar": "3",
                    "rule": "half_up",
                }
            ],
            **base,
        }
    )["results"][0]["value"]
    split = solve(
        {
            "operations": [
                {"op": "add", "a": {"amount": "1.40", "currency": "EUR"}, "b": {"amount": "2.80", "currency": "EUR"}},
                {"op": "mul", "amount": {"amount": "1.40", "currency": "EUR"}, "scalar": "3", "rule": "half_up"},
                {"op": "mul", "amount": {"amount": "2.80", "currency": "EUR"}, "scalar": "3", "rule": "half_up"},
            ],
            **base,
        }
    )["results"]
    assert json_equal(split[1]['value']['amount'], '4.20')
    assert json_equal(split[2]['value']['amount'], '8.40')
    assert json_equal(direct['amount'], '12.60')


@pytest.mark.parametrize('rule,positive,negative', [
    ('half_up', '0.03', '-0.03'), ('half_down', '0.02', '-0.02'), ('half_even', '0.02', '-0.02'),
    ('toward_zero', '0.02', '-0.02'), ('away_from_zero', '0.03', '-0.03'),
    ('always_up', '0.03', '-0.02'), ('always_down', '0.02', '-0.03')])
def test_signed_rounding_ties(rule, positive, negative, solve):
    out = solve({'operations': [{'op': 'create', 'amount': value, 'currency': 'USD', 'rule': rule} for value in ('0.025', '-0.025')]})
    assert json_equal([r['value']['amount'] for r in out['results']], [positive, negative])


@pytest.mark.parametrize('rule,parts', [('half_up', ['0.02', '0.04', '0.04']), ('half_even', ['0.02', '0.04', '0.04']),
                                     ('toward_zero', ['-0.04', '-0.03', '-0.03']), ('away_from_zero', ['-0.02', '-0.04', '-0.04'])])
def test_allocation_first_part_gets_entire_signed_remainder(solve, rule, parts):
    amount = '-0.10' if parts[0].startswith('-') else '0.10'
    out = solve({'operations': [{'op': 'allocate', 'amount': {'amount': amount, 'currency': 'USD'}, 'parts': 3, 'rule': rule}]})
    # Positive half rules round 0.10/3 to 0.03, unlike away_from_zero.
    expected = ['0.04', '0.03', '0.03'] if rule in ('half_up', 'half_even') else parts
    assert json_equal([r['amount'] for r in out['results'][0]['parts']], expected)


def test_conversion_exact_reciprocal_direct_priority_and_no_hops(solve):
    amount = {'amount': '1.00', 'currency': 'USD'}
    reverse = solve({'operations': [{'op': 'convert', 'amount': amount, 'to': 'EUR', 'rates': {'EUR/USD': '6'}}]})
    assert json_equal(reverse['results'][0]['value'], {'amount': '0.17', 'currency': 'EUR'})
    direct = solve({'operations': [{'op': 'convert', 'amount': amount, 'to': 'EUR', 'rates': {'USD/EUR': '2', 'EUR/USD': '6'}}]})
    assert json_equal(direct['results'][0]['value']['amount'], '2.00')
    identity = solve({'operations': [{'op': 'convert', 'amount': amount, 'to': 'USD'}]})
    assert json_equal(identity['results'][0]['value'], amount)
    with pytest.raises(ValueError): solve({'operations': [{'op': 'convert', 'amount': amount, 'to': 'GBP', 'rates': {'USD/EUR': '2', 'EUR/GBP': '3'}}]})


def test_currency_defaults_overrides_and_unknown_precision(solve):
    out = solve({'operations': [{'op': 'create', 'amount': '1.5', 'currency': 'JPY'}, {'op': 'create', 'amount': '1', 'currency': 'GBP'}]})
    assert json_equal([r['value']['amount'] for r in out['results']], ['2', '1.00'])
    out = solve({'currencies': {'USD': 3}, 'unknown_currency_decimals': 1,
                 'operations': [{'op': 'create', 'amount': '1.2345', 'currency': 'USD'}, {'op': 'create', 'amount': '1.25', 'currency': 'XYZ'}]})
    assert json_equal([r['value']['amount'] for r in out['results']], ['1.234', '1.2'])
    with pytest.raises(ValueError): solve({'operations': [{'op': 'create', 'amount': '1', 'currency': 'XYZ'}]})


@pytest.mark.parametrize('requirement', ['FR-09', 'FR-10'], ids=lambda value: value)
def test_parse_format_and_deserialize_preserve_exact_units(solve, requirement):
    money = solve({'operations': [{'op': 'parse', 'text': '  +001.230   USD  '}]})['results'][0]['value']
    formatted = solve({'operations': [{'op': 'format', 'amount': money}]})['results'][0]['value']
    parsed = solve({'operations': [{'op': 'parse', 'text': formatted}]})['results'][0]['value']
    encoded = solve({'operations': [{'op': 'serialize', 'amount': money}]})['results'][0]['json']
    decoded = solve({'operations': [{'op': 'deserialize', 'json': encoded}]})['results'][0]['value']
    if requirement is None or requirement == 'FR-09':
        assert json_equal(money, {'amount': '1.23', 'currency': 'USD'})
        assert json_equal(formatted, '1.23 USD')
        assert json_equal(parsed, money)
    if requirement is None or requirement == 'FR-10':
        assert json_equal(encoded, money) and json_equal(decoded, money)


def test_currency_comparison_total_order(solve):
    a = {'amount': '999.00', 'currency': 'EUR'}; b = {'amount': '-999.00', 'currency': 'USD'}
    out = solve({'operations': [{'op': 'compare', 'a': a, 'b': b}, {'op': 'compare', 'a': b, 'b': a}, {'op': 'compare', 'a': a, 'b': dict(a)}]})
    assert json_equal([r['ordering'] for r in out['results']], [-1, 1, 0])


def test_conversion_retains_exact_rate_digits_past_decimal_context(solve):
    amount = {'amount': '1.00', 'currency': 'USD'}
    operations = [
        {'op': 'convert', 'amount': amount, 'to': 'EUR', 'rates': {'EUR/USD': '8.000000000000000000000000000000000001'}, 'rule': 'half_up'},
        {'op': 'convert', 'amount': amount, 'to': 'EUR', 'rates': {'USD/EUR': '0.125000000000000000000000000000000001'}, 'rule': 'half_down'},
    ]
    assert json_equal([r['value']['amount'] for r in solve({'operations': operations})['results']], ['0.12', '0.13'])


@pytest.mark.parametrize('requirement', ['FR-01', 'FR-03', 'FR-04'], ids=lambda value: value)
def test_exact_add_sub_and_scalar_arithmetic(solve, requirement):
    from copy import deepcopy
    a = {'amount': '1.25', 'currency': 'USD'}; b = {'amount': '2.50', 'currency': 'USD'}
    inp = {'operations': [{'op': 'add', 'a': a, 'b': b}, {'op': 'sub', 'a': a, 'b': b},
                          {'op': 'mul', 'amount': a, 'scalar': '-2'}, {'op': 'div', 'amount': b, 'scalar': '-2'}]}
    before = deepcopy(inp); out = solve(inp)
    if requirement is None or requirement == 'FR-01':
        assert json_equal(inp, before)
        assert all(result['value'] is not a and result['value'] is not b for result in out['results'])
        assert all((json_equal(result['value']['currency'], 'USD') for result in out['results']))
    if requirement is None or requirement == 'FR-03':
        assert json_equal([r['value']['amount'] for r in out['results'][:2]], ['3.75', '-1.25'])
        with pytest.raises(ValueError): solve({'operations': [{'op': 'add', 'a': a, 'b': {**b, 'currency': 'EUR'}}]})
    if requirement is None or requirement == 'FR-04':
        assert json_equal([r['value']['amount'] for r in out['results'][2:]], ['-2.50', '-1.25'])


@pytest.mark.parametrize('op', [
    {'op': 'mul', 'amount': {'amount': '1.00', 'currency': 'USD'}, 'scalar': True},
    {'op': 'div', 'amount': {'amount': '1.00', 'currency': 'USD'}, 'scalar': 1.5},
    {'op': 'deserialize', 'json': {'amount': '1.001', 'currency': 'USD'}},
    {'op': 'add', 'a': {'amount': '1.001', 'currency': 'USD'}, 'b': {'amount': '1.00', 'currency': 'USD'}},
], ids=['bool_scalar', 'float_scalar', 'inexact_deserialize', 'inexact_operand'])
def test_float_bool_scalars_and_inexact_stored_operands_are_rejected(solve, op):
    with pytest.raises(ValueError): solve({'operations': [op]})
