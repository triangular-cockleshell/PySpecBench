"""Canonical minor-unit representation, independent of operation implementation."""
from functional_tests.shared.jsonutil import json_equal
import re


def money_precision(actual, input_data, workdir, args):
    table = {'USD': 2, 'EUR': 2, 'GBP': 2, 'JPY': 0, **input_data.get('currencies', {})}
    for result in actual['results']:
        values = list(result.get('parts', []))
        values += [result[field] for field in ('value', 'json') if type(result.get(field)) is dict]
        for value in values:
            digits = table.get(value['currency'], input_data.get('unknown_currency_decimals'))
            assert type(digits) is int
            pattern = r'-?(?:0|[1-9][0-9]*)' + (rf'\.[0-9]{{{digits}}}' if digits else '')
            assert re.fullmatch(pattern, value['amount'])
            assert not json_equal(value['amount'], '-0' + ('.' + '0' * digits if digits else ''))
