from functional_tests.P028._common import json_chain
import json
import pathlib
from copy import deepcopy

import pytest

from functional_tests.shared.jsonutil import json_equal, assert_matches

from functional_tests.shared.case_runner import case_input, load_cases
from functional_tests.shared.artifacts import read_subject_bytes


def _store_bytes(name):
    return read_subject_bytes(pathlib.Path.cwd(), name)

_PUBLIC_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "public_cases.json")
_HIDDEN_CASES = load_cases(pathlib.Path(__file__).parent / "cases" / "hidden_cases.json")

PUBLIC = [c["input"] for c in _PUBLIC_CASES if c.get("expect_error") is None]
HIDDEN = [c["input"] for c in _HIDDEN_CASES if c.get("expect_error") is None]
ALL_INPUTS = PUBLIC + HIDDEN
ERROR_CASES = [c for c in _PUBLIC_CASES + _HIDDEN_CASES if c.get("expect_error")]

PASS = "correct horse battery staple"
NEW_PASS = "another long passphrase"


def _cmd(command, **extra):
    base = {
        "command": command,
        "store_path": "vault.bin",
        "passphrase": PASS,
        "new_passphrase": None,
        "key": None,
        "value": None,
        "kdf": None,
        "bundle": None,
    }
    base.update(extra)
    return base


def _init(solve, path="vault.bin", passphrase=PASS):
    out = solve(_cmd("init", store_path=path, passphrase=passphrase))
    assert out["ok"] is True
    return path


def _seed_store(path="vault.bin", values=None, **parameters):
    """Prepare the documented interoperable format without unrelated API calls."""
    from functional_tests.P033.format_oracle import trusted_fixture
    raw = trusted_fixture(PASS, values, **parameters)
    pathlib.Path(path).write_bytes(raw)
    return raw


def _initialized_logical_state(directory, inp, actual):
    """Init-only comparison: required success plus authenticated logical state.

    Optional report extensions may contain secure random material at arbitrary
    locations. Do not recursively delete fields by name, nor apply this
    projection to get results or user data.
    """
    from functional_tests.P033.contracts import validate_output
    from functional_tests.P033.format_oracle import inspect_file, decode
    assert inp['command'] == 'init', 'This determinism fixture is init-only'
    validate_output(actual, inp, directory)
    kdf = inp.get('kdf') or {}
    iterations = 200000 if kdf.get('iterations') is None else kdf['iterations']
    salt = None if kdf.get('salt') is None else decode(kdf['salt'], nonempty=True)
    state = inspect_file(directory, inp['store_path'], inp['passphrase'],
                         expected_values={}, expected_revisions={}, expected_next_revision=1,
                         expected_iterations=iterations, expected_salt=salt)
    envelope = state['envelope']
    return {'ok': actual['ok'], 'format': envelope['format'], 'version': envelope['version'],
            'cipher': envelope['cipher'], 'algorithm': envelope['kdf']['algorithm'],
            'iterations': envelope['kdf']['iterations'], 'next_revision': envelope['next_revision'],
            'values': state['values'], 'revisions': state['revisions']}


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_determinism(independent_solve, inp, workdir):
    assert inp['command'] == 'init', 'Every collected determinism case must be init-only'
    first_dir = workdir / "run1"
    second_dir = workdir / "run2"
    # A backend may legitimately bind its default root during import. Equivalent
    # empty filesystems therefore need independent module/process state too.
    with independent_solve(first_dir) as solve:
        first = solve(deepcopy(inp))
    with independent_solve(second_dir) as solve:
        second = solve(deepcopy(inp))
    first_state = _initialized_logical_state(first_dir, inp, first)
    second_state = _initialized_logical_state(second_dir, inp, second)
    assert json_equal(first_state, second_state)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_json_compatible(solve, inp, workdir):
    out = solve(inp)
    assert json_equal(json.loads(json.dumps(out)), out)


@pytest.mark.parametrize("inp", ALL_INPUTS)
def test_output_schema(solve, inp, workdir):
    from functional_tests.P033.contracts import validate_output
    validate_output(solve(inp), inp, workdir)


@pytest.mark.parametrize("case", ERROR_CASES, ids=[c["name"] for c in ERROR_CASES])
def test_structural_inputs_raise_value_error(solve, case, workdir):
    with pytest.raises(ValueError):
        solve(case_input(case, workdir))


def test_full_lifecycle(solve, workdir):
    _init(solve)
    assert solve(_cmd("put", key="name", value="ada"))["ok"] is True
    got = solve(_cmd("get", key="name"))
    assert got["ok"] is True
    assert json_equal(got['result']['value'], 'ada')
    listed = solve(_cmd("list"))
    assert listed["ok"] is True
    keys = [entry["key"] for entry in listed["result"]["keys"]]
    assert json_equal(keys, ['name'])
    assert solve(_cmd("delete", key="name"))["ok"] is True
    listed_after = solve(_cmd("list"))
    assert json_equal(listed_after['result']['keys'], [])
    with pytest.raises(ValueError):
        solve(_cmd("get", key="name"))


def test_list_count_reports_integer_inventory_size(solve, workdir):
    """List count is a required integer, independent of ciphertext layout."""
    for index, values in enumerate(({}, {'a': 1}, {'a': 2}, {'a': 2, 'b': 3}, {'b': 3})):
        path = f'count-{index}.bin'
        _seed_store(path, values)
        expected = len(values)
        result = solve(_cmd('list', store_path=path))['result']
        assert type(result['count']) is int
        assert json_equal(result['count'], expected) and json_equal(len(result['keys']), expected)


def test_delete_missing_key_is_atomic_error(solve, workdir):
    from functional_tests.P033.format_oracle import trusted_fixture
    pathlib.Path('vault.bin').write_bytes(trusted_fixture(PASS, {'kept': 1}))
    before = _store_bytes('vault.bin')
    with pytest.raises(ValueError): solve(_cmd('delete', key='missing'))
    assert json_equal(_store_bytes('vault.bin'), before)


def test_delete_existing_key_preserves_remaining_store(solve, workdir):
    """FR-05 deletion is observed without relying on project put/get/list."""
    from functional_tests.P033.format_oracle import trusted_fixture, inspect_file
    pathlib.Path('vault.bin').write_bytes(trusted_fixture(
        PASS, {'kept': [1, False], 'removed': 'value'},
        revisions={'kept': 3, 'removed': 7}, next_revision=9))
    assert solve(_cmd('delete', key='removed'))['ok'] is True
    inspect_file(workdir, 'vault.bin', PASS, expected_values={'kept': [1, False]},
                 expected_revisions={'kept': 3}, expected_next_revision=9)


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-03'], ids=lambda value: value)
def test_all_json_types_round_trip(solve, workdir, requirement):
    from functional_tests.P033.format_oracle import inspect_file
    values = {'dict': {'a': [1, 2], 'b': None}, 'list': [1, 'x', False], 'str': 'héllo',
              'int': 42, 'float': 3.5, 'bool': True, 'null': None}
    if requirement is None or requirement == 'FR-02':
        _seed_store()
        stored = [solve(_cmd('put', key=key, value=value)) for key, value in values.items()]
        assert all(result['ok'] is True for result in stored)
        assert pathlib.Path('vault.bin').is_file()
        assert 'héllo'.encode('utf8') not in _store_bytes('vault.bin')
        inspect_file(workdir, 'vault.bin', PASS, expected_values=values)
    if requirement is None or requirement == 'FR-03':
        _seed_store(values=values)
        for key, value in values.items():
            assert json_equal(solve(_cmd('get', key=key))['result']['value'], value)


def test_wrong_passphrase_rejected(solve, workdir):
    _seed_store(values={'k': 1})
    with pytest.raises(ValueError):
        solve(_cmd("get", key="k", passphrase="totally wrong"))


def test_tamper_detected(solve, workdir):
    _seed_store(values={'k': 'secret-value'})
    data = _store_bytes("vault.bin")
    mid = len(data) // 2
    pathlib.Path("vault.bin").write_bytes(data[:mid] + bytes([data[mid] ^ 0x01]) + data[mid + 1:])
    with pytest.raises(ValueError):
        solve(_cmd("get", key="k"))


def test_auth_failure_leaves_file_unchanged(solve, workdir):
    _seed_store(values={'k': 1})
    before = _store_bytes("vault.bin")
    with pytest.raises(ValueError):
        solve(_cmd("get", key="k", passphrase="wrong passphrase"))
    after = _store_bytes("vault.bin")
    assert json_equal(before, after)


def test_rotate_switches_passphrase(solve, workdir):
    from functional_tests.P033.format_oracle import trusted_fixture, inspect_file
    pathlib.Path('vault.bin').write_bytes(trusted_fixture(PASS, {'k': 'v'}))
    assert solve(_cmd("rotate", new_passphrase=NEW_PASS))["ok"] is True
    inspect_file(workdir, 'vault.bin', NEW_PASS, expected_values={'k': 'v'})
    with pytest.raises(AssertionError):
        inspect_file(workdir, 'vault.bin', PASS)


def test_export_import_round_trip(solve, workdir):
    from functional_tests.P033.format_oracle import trusted_fixture, inspect_file
    pathlib.Path('src.bin').write_bytes(trusted_fixture(PASS, {'a': 1, 'b': 'two'}))
    exported = solve(_cmd("export", store_path="src.bin"))
    bundle = exported["result"]["bundle"]
    assert isinstance(bundle, str) and bundle
    imported = solve(_cmd("import", store_path="dst.bin", bundle=bundle))
    assert imported["ok"] is True
    inspect_file(workdir, 'dst.bin', PASS, expected_values={'a': 1, 'b': 'two'})


def test_passphrase_never_in_output(solve, workdir):
    outs = [solve(_cmd('init'))]
    outs.append(solve(_cmd("put", key="k", value=1)))
    outs.append(solve(_cmd("get", key="k")))
    outs.append(solve(_cmd("list")))
    blob = json.dumps(outs)
    assert PASS not in blob


def test_oversized_value_rejected(solve, workdir):
    _seed_store()
    big = "x" * (1 * 1024 * 1024 + 1)
    with pytest.raises(ValueError):
        solve(_cmd("put", key="big", value=big))


@pytest.mark.parametrize('requirement', ['FR-04', 'FR-09'], ids=lambda value: value)
def test_persisted_value_revisions_survive_delete_rotate_and_bundle(solve, workdir, requirement):
    if requirement is None or requirement == 'FR-04':
        _seed_store(values={'a': 2, 'b': 3}, revisions={'a': 2, 'b': 3}, next_revision=4)
        entries = solve(_cmd('list'))['result']['keys']
        _seed_store('updated.bin', {'a': 4, 'b': 3}, revisions={'a': 4, 'b': 3}, next_revision=5)
        updated = solve(_cmd('list', store_path='updated.bin'))['result']['keys']
        assert json_equal([(e['key'], e['modified_at']) for e in entries], [('a', 2), ('b', 3)])
        assert all(type(e['payload_size_bytes']) is int and e['payload_size_bytes'] > 0 for e in entries)
        assert json_equal([(e['key'], e['modified_at']) for e in updated], [('a', 4), ('b', 3)])
    if requirement is None or requirement == 'FR-09':
        from functional_tests.P033.format_oracle import trusted_fixture, inspect_file
        # Export/import should not fail its FR because unrelated rotation,
        # list or get operations are wrong. Inspect the interoperable format.
        pathlib.Path('vault.bin').write_bytes(trusted_fixture(
            PASS, {'a': 4, 'b': 3}, revisions={'a': 4, 'b': 3}, next_revision=5))
        bundle = solve(_cmd('export'))['result']['bundle']
        assert solve(_cmd('import', store_path='copy.bin', bundle=bundle))['ok'] is True
        inspect_file(workdir, 'copy.bin', PASS, expected_values={'a': 4, 'b': 3},
                     expected_revisions={'a': 4, 'b': 3}, expected_next_revision=5)


@pytest.mark.parametrize('requirement', ['FR-02', 'FR-10'], ids=lambda value: value)
def test_failed_put_does_not_change_file_or_consume_revision(solve, workdir, requirement):
    from functional_tests.P033.format_oracle import inspect_file
    before = _seed_store(values={'a': 1})
    rejected = False
    try: solve(_cmd('put', key='bad', value=float('nan')))
    except ValueError: rejected = True
    if requirement is None or requirement == 'FR-10':
        assert rejected
    if requirement is None or requirement == 'FR-02':
        assert json_equal(_store_bytes('vault.bin'), before)
        solve(_cmd('put', key='b', value=2))
        inspect_file(workdir, 'vault.bin', PASS, expected_values={'a': 1, 'b': 2},
                     expected_revisions={'a': 1, 'b': 2}, expected_next_revision=3)


@pytest.mark.parametrize('requirement', ['FR-08', 'FR-09'], ids=lambda value: value)
def test_identical_rotation_and_existing_import_leave_bytes_unchanged(solve, workdir, requirement):
    before = _seed_store(values={'a': 1})
    if requirement is None or requirement == 'FR-08':
        with pytest.raises(ValueError): solve(_cmd('rotate', new_passphrase=PASS))
        assert json_equal(_store_bytes('vault.bin'), before)
    if requirement is None or requirement == 'FR-09':
        from functional_tests.P033.format_oracle import encode
        bundle = encode(before)
        with pytest.raises(ValueError): solve(_cmd('import', bundle=bundle))
        assert json_equal(_store_bytes('vault.bin'), before)


def test_user_value_equal_to_passphrase_is_returned_exactly(solve, workdir):
    _seed_store(values={'user-value': PASS})
    assert json_equal(solve(_cmd('get', key='user-value'))['result']['value'], PASS)


def test_init_existing_store_rejected_and_fresh_stores_are_randomized(solve, workdir):
    _init(solve, 'one.bin'); before = _store_bytes('one.bin')
    with pytest.raises(ValueError): _init(solve, 'one.bin')
    assert json_equal(_store_bytes('one.bin'), before)
    _init(solve, 'two.bin')
    assert not json_equal(_store_bytes('two.bin'), before)


def test_ciphertext_file_does_not_contain_plaintext_value(solve, workdir):
    _seed_store(); value = 'distinctive-user-secret-value-Long-Enough-9137'
    solve(_cmd('put', key='k', value=value))
    assert value.encode('utf8') not in _store_bytes('vault.bin')
    from functional_tests.P033.format_oracle import inspect_file
    inspect_file(workdir, 'vault.bin', PASS, expected_values={'k': value})


def test_explicit_portability_salt_still_uses_randomized_encryption(solve, workdir):
    kdf = {'salt': 'MDEyMzQ1Njc4OWFiY2RlZg=='}
    solve(_cmd('init', store_path='a.bin', kdf=kdf)); solve(_cmd('init', store_path='b.bin', kdf=kdf))
    solve(_cmd('put', store_path='a.bin', key='k', value='v')); solve(_cmd('put', store_path='b.bin', key='k', value='v'))
    assert not json_equal(_store_bytes('a.bin'), _store_bytes('b.bin'))
    from functional_tests.P033.format_oracle import inspect_file
    first = inspect_file(workdir, 'a.bin', PASS, expected_values={'k': 'v'}, expected_salt=b'0123456789abcdef')
    second = inspect_file(workdir, 'b.bin', PASS, expected_values={'k': 'v'}, expected_salt=b'0123456789abcdef')
    assert first['nonces'].isdisjoint(second['nonces'])


def test_default_salt_and_mutation_nonces_are_fresh(solve, workdir):
    from functional_tests.P033.format_oracle import inspect_file, decode
    _init(solve, path='a.bin'); _init(solve, path='b.bin')
    first = inspect_file(workdir, 'a.bin', PASS, expected_values={})
    second = inspect_file(workdir, 'b.bin', PASS, expected_values={})
    assert len(first['salt']) == len(second['salt']) == 16 and first['salt'] != second['salt']
    old_auth = first['envelope']['auth']['nonce']
    solve(_cmd('put', store_path='a.bin', key='k', value='v'))
    updated = inspect_file(workdir, 'a.bin', PASS, expected_values={'k': 'v'})
    assert updated['envelope']['auth']['nonce'] != old_auth
    old_nonces = updated['nonces'] | {decode(old_auth)}
    solve(_cmd('put', store_path='a.bin', key='k', value='v'))
    overwritten = inspect_file(workdir, 'a.bin', PASS, expected_values={'k': 'v'})
    assert old_nonces.isdisjoint(overwritten['nonces'])


@pytest.mark.parametrize('iterations,accepted', [
    (None, True), (200000, True), (200001, True),
    (199999, False), (0, False), (-1, False), (True, False), (200000.0, False), ('200000', False),
], ids=['default', 'minimum', 'above', 'below', 'zero', 'negative', 'boolean', 'float', 'string'])
def test_kdf_fixed_iteration_policy(solve, workdir, iterations, accepted):
    inp = _cmd('init', kdf={'salt': 'MDEyMzQ1Njc4OWFiY2RlZg==', 'iterations': iterations})
    if accepted:
        assert solve(inp)['ok'] is True
        assert pathlib.Path('vault.bin').is_file()
        from functional_tests.P033.format_oracle import inspect_file
        inspect_file(workdir, 'vault.bin', PASS, expected_values={},
                     expected_iterations=200000 if iterations is None else iterations,
                     expected_salt=b'0123456789abcdef', expected_next_revision=1)
    else:
        with pytest.raises(ValueError): solve(inp)
        assert not pathlib.Path('vault.bin').exists(), 'Invalid KDF input created a store'


@pytest.mark.parametrize('kdf', ['omit', None, {}, {'iterations': None}, {'iterations': 200001}],
                         ids=['omitted-kdf', 'null-kdf', 'omitted-iterations', 'null-iterations', 'explicit-iterations'])
def test_actual_kdf_default_and_explicit_parameters(solve, workdir, kdf):
    from functional_tests.P033.format_oracle import inspect_file
    source = _cmd('init', kdf=None if kdf == 'omit' else kdf)
    if kdf == 'omit': source.pop('kdf')
    assert solve(source)['ok'] is True
    effective = 200001 if type(kdf) is dict and kdf.get('iterations') == 200001 else 200000
    observed = inspect_file(workdir, 'vault.bin', PASS, expected_iterations=effective,
                            expected_values={}, expected_next_revision=1)
    assert len(observed['salt']) == 16


def test_external_known_envelope_gets_every_json_type(solve, workdir):
    from functional_tests.P033.format_oracle import trusted_fixture
    values = {'a': [False, 0, None], 'b': {'text': 'héllo'}, 'c': '',
              'd': None, 'e': True, 'f': 1.25, 'g': PASS}
    pathlib.Path('vault.bin').write_bytes(trusted_fixture(PASS, values, iterations=200001))
    for key, value in values.items():
        assert json_equal(solve(_cmd('get', key=key))['result']['value'], value)


def test_list_matches_independent_ciphertext_size(solve, workdir):
    from functional_tests.P033.format_oracle import inspect_file
    values = {'a': 'héllo', 'b': None, 'c': {'bool': False}}
    _seed_store(values=values)
    observed = inspect_file(workdir, 'vault.bin', PASS, expected_values=values,
                            expected_revisions={'a': 1, 'b': 2, 'c': 3}, expected_next_revision=4)
    result = solve(_cmd('list'))['result']
    expected = [{'key': key, 'modified_at': observed['revisions'][key],
                 'payload_size_bytes': observed['payload_sizes'][key]} for key in sorted(values)]
    assert_matches(result, {'keys': expected, 'count': 3})


def test_rotate_independent_crypto_preserves_revisions(solve, workdir):
    from functional_tests.P033.format_oracle import inspect_file, trusted_fixture
    values = {'a': [1, False], 'z': 'secret'}
    old = trusted_fixture(PASS, values, iterations=200001, revisions={'a': 2, 'z': 7}, next_revision=11)
    pathlib.Path('vault.bin').write_bytes(old)
    assert solve(_cmd('rotate', new_passphrase=NEW_PASS))['ok'] is True
    observed = inspect_file(workdir, 'vault.bin', NEW_PASS, expected_values=values,
                            expected_iterations=200001, expected_revisions={'a': 2, 'z': 7},
                            expected_next_revision=11)
    assert len(observed['salt']) == 16 and observed['salt'] != b'trusted-salt-1234'
    with pytest.raises(AssertionError): inspect_file(workdir, 'vault.bin', PASS)


def test_external_bundle_import_and_export_are_interoperable(solve, workdir):
    from functional_tests.P033.format_oracle import encode, decode, inspect_file, inspect_bundle, trusted_fixture
    values = {'a': {'yes': True}, 'empty': '', 'null': None}
    raw = trusted_fixture(PASS, values, iterations=200001, revisions={'a': 3, 'empty': 4, 'null': 8}, next_revision=12)
    assert solve(_cmd('import', bundle=encode(raw)))['ok'] is True
    observed = inspect_file(workdir, 'vault.bin', PASS, expected_values=values,
                            expected_iterations=200001, expected_revisions={'a': 3, 'empty': 4, 'null': 8},
                            expected_next_revision=12)
    assert _store_bytes('vault.bin') == raw
    exported = solve(_cmd('export'))['result']['bundle']
    inspect_bundle(exported, PASS, expected_values=values, expected_iterations=200001)
    assert decode(exported) == raw and _store_bytes('vault.bin') == raw
    assert observed['envelope']['next_revision'] == 12


@pytest.mark.parametrize('field', ['ciphertext', 'tag', 'nonce', 'auth-tag', 'auth-nonce',
                                  'salt', 'iterations', 'revision', 'next-revision', 'key-name'], ids=str)
def test_each_authenticated_field_tamper_rejected(solve, workdir, field):
    from functional_tests.P033.format_oracle import canonical, decode, encode, trusted_fixture
    envelope = json.loads(trusted_fixture(PASS, {'k': 'secret'}))
    def flip(value):
        raw = decode(value)
        return encode(bytes([raw[0] ^ 1]) + raw[1:])
    if field in ('ciphertext', 'tag', 'nonce'): envelope['entries']['k'][field] = flip(envelope['entries']['k'][field])
    elif field.startswith('auth-'):
        name = field[5:]; envelope['auth'][name] = flip(envelope['auth'][name])
    elif field == 'salt': envelope['kdf']['salt'] = flip(envelope['kdf']['salt'])
    elif field == 'iterations': envelope['kdf']['iterations'] += 1
    elif field == 'revision': envelope['entries']['k']['modified_at'] = 2; envelope['next_revision'] = 3
    elif field == 'next-revision': envelope['next_revision'] += 1
    else: envelope['entries']['z'] = envelope['entries'].pop('k')
    raw = canonical(envelope); pathlib.Path('vault.bin').write_bytes(raw)
    with pytest.raises(ValueError): solve(_cmd('get', key='z' if field == 'key-name' else 'k'))
    assert _store_bytes('vault.bin') == raw


@pytest.mark.parametrize('invalid', ['duplicate-key', 'unknown-field', 'boolean-version', 'boolean-iterations',
                                    'non-finite', 'unpadded-base64', 'wrong-algorithm', 'future-version'], ids=str)
def test_external_malformed_envelope_rejected(solve, workdir, invalid):
    from functional_tests.P033.format_oracle import canonical, trusted_fixture
    raw = trusted_fixture(PASS, {'k': 'secret'})
    envelope = json.loads(raw)
    if invalid == 'duplicate-key': raw = raw.replace(b'"version":1', b'"version":1,"version":1')
    elif invalid == 'non-finite': raw = raw.replace(b'"version":1', b'"version":NaN')
    else:
        if invalid == 'unknown-field': envelope['surprise'] = 1
        elif invalid == 'boolean-version': envelope['version'] = True
        elif invalid == 'boolean-iterations': envelope['kdf']['iterations'] = True
        elif invalid == 'unpadded-base64': envelope['auth']['tag'] = envelope['auth']['tag'].rstrip('=')
        elif invalid == 'wrong-algorithm': envelope['kdf']['algorithm'] = 'PBKDF2-HMAC-SHA1'
        elif invalid == 'future-version': envelope['version'] = 2
        raw = canonical(envelope)
    pathlib.Path('vault.bin').write_bytes(raw)
    with pytest.raises(ValueError): solve(_cmd('get', key='k'))
    assert _store_bytes('vault.bin') == raw


def test_exact_canonical_value_size_limit(solve, workdir):
    from functional_tests.P033.format_oracle import canonical, inspect_file
    _seed_store()
    value = 'x' * (1048576 - 2)
    assert len(canonical(value)) == 1048576
    assert solve(_cmd('put', key='edge', value=value))['ok'] is True
    inspect_file(workdir, 'vault.bin', PASS, expected_values={'edge': value})
    before = _store_bytes('vault.bin')
    with pytest.raises(ValueError): solve(_cmd('put', key='too-large', value=value + 'x'))
    assert _store_bytes('vault.bin') == before
