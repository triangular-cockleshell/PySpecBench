"""Independent decoder for the public secretsafe envelope version 1.

Only trusted cryptographic primitives are used. No submitted modules, claimed
keys or subject decryption results enter this oracle. All I/O is outside timing.
"""
from __future__ import annotations
import base64
import hashlib
import json
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from functional_tests.shared.artifacts import read_subject_bytes
from functional_tests.shared.jsonutil import json_equal, strict_loads, validate_json

FORMAT = 'secretsafe-envelope'
VERSION = 1
KDF = 'PBKDF2-HMAC-SHA256'
CIPHER = 'AES-256-GCM'
VALUE_PREFIX = b'secretsafe-value-v1\x00'
AUTH_PREFIX = b'secretsafe-envelope-v1\x00'


def canonical(value):
    validate_json(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def encode(raw):
    return base64.b64encode(raw).decode('ascii')


def decode(value, *, length=None, nonempty=False):
    assert type(value) is str, 'Encoded binary field must be a string'
    try:
        raw = base64.b64decode(value.encode('ascii'), validate=True)
    except (ValueError, UnicodeError) as error:
        raise AssertionError('Invalid standard base64 field') from error
    assert encode(raw) == value, 'Binary encoding is not canonical padded standard base64'
    assert not nonempty or raw, 'Binary field must be nonempty'
    assert length is None or len(raw) == length, 'Binary field has wrong decoded length'
    return raw


def _closed(value, fields):
    assert type(value) is dict and set(value) == set(fields), 'Envelope object fields differ'


def value_aad(key, revision):
    return VALUE_PREFIX + canonical({'key': key, 'modified_at': revision, 'version': VERSION})


def inspect_bytes(raw, passphrase, *, expected_values=None, expected_iterations=None,
                  expected_salt=None, expected_revisions=None, expected_next_revision=None,
                  decrypt_values=True):
    """Authenticate persisted parameters and optionally decrypt every user value."""
    assert type(raw) is bytes and type(passphrase) is str
    try:
        envelope = strict_loads(raw.decode('utf-8'))
    except (ValueError, UnicodeError) as error:
        raise AssertionError('Envelope must be strict UTF-8 JSON') from error
    assert canonical(envelope) == raw, 'Persisted envelope is not canonical UTF-8 JSON'
    _closed(envelope, ('format', 'version', 'kdf', 'cipher', 'next_revision', 'entries', 'auth'))
    assert envelope['format'] == FORMAT and type(envelope['version']) is int and envelope['version'] == VERSION
    assert envelope['cipher'] == CIPHER
    _closed(envelope['kdf'], ('algorithm', 'iterations', 'salt'))
    kdf = envelope['kdf']
    assert kdf['algorithm'] == KDF
    assert type(kdf['iterations']) is int and kdf['iterations'] >= 200000
    salt = decode(kdf['salt'], nonempty=True)
    if expected_iterations is not None:
        assert kdf['iterations'] == expected_iterations, 'Wrong effective iteration declaration'
    if expected_salt is not None:
        assert salt == expected_salt, 'Persisted salt differs from the supplied salt'
    key = hashlib.pbkdf2_hmac('sha256', passphrase.encode('utf-8'), salt, kdf['iterations'], dklen=32)
    assert type(envelope['next_revision']) is int and envelope['next_revision'] >= 1
    assert type(envelope['entries']) is dict
    _closed(envelope['auth'], ('nonce', 'tag'))
    auth_nonce = decode(envelope['auth']['nonce'], length=12)
    auth_tag = decode(envelope['auth']['tag'], length=16)
    nonces = {auth_nonce}
    parsed = {}
    for name, row in envelope['entries'].items():
        assert type(name) is str and name and all(
            c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.' for c in name), 'Invalid entry key'
        _closed(row, ('modified_at', 'nonce', 'ciphertext', 'tag'))
        assert type(row['modified_at']) is int and 1 <= row['modified_at'] < envelope['next_revision']
        nonce = decode(row['nonce'], length=12)
        assert nonce not in nonces, 'AES-GCM nonce reused with the same key'
        nonces.add(nonce)
        parsed[name] = (nonce, decode(row['ciphertext']), decode(row['tag'], length=16))
    core = {name: value for name, value in envelope.items() if name != 'auth'}
    try:
        assert AESGCM(key).decrypt(auth_nonce, auth_tag, AUTH_PREFIX + canonical(core)) == b''
    except InvalidTag as error:
        raise AssertionError('Independent envelope authentication failed: actual KDF or integrity differs') from error
    values = {}
    if decrypt_values:
        for name, (nonce, ciphertext, tag) in parsed.items():
            try:
                plaintext = AESGCM(key).decrypt(nonce, ciphertext + tag,
                                                value_aad(name, envelope['entries'][name]['modified_at']))
                value = strict_loads(plaintext.decode('utf-8'))
            except (InvalidTag, ValueError, UnicodeError) as error:
                raise AssertionError('Independent value authentication/decode failed') from error
            assert canonical(value) == plaintext and len(plaintext) <= 1048576
            values[name] = value
    if expected_values is not None:
        assert decrypt_values and json_equal(values, expected_values), 'Persisted complete user values differ'
    revisions = {name: row['modified_at'] for name, row in envelope['entries'].items()}
    if expected_revisions is not None:
        assert json_equal(revisions, expected_revisions), 'Persisted logical revisions differ'
    if expected_next_revision is not None:
        assert envelope['next_revision'] == expected_next_revision
    return {'envelope': envelope, 'values': values, 'revisions': revisions,
            'payload_sizes': {name: len(row[1]) for name, row in parsed.items()},
            'salt': salt, 'nonces': nonces}


def inspect_file(workdir, name, passphrase, **expected):
    raw = read_subject_bytes(workdir, name)
    return inspect_bytes(raw, passphrase, **expected)


def inspect_bundle(bundle, passphrase, **expected):
    return inspect_bytes(decode(bundle, nonempty=True), passphrase, **expected)


def trusted_fixture(passphrase, values=None, *, iterations=200000, salt=b'trusted-salt-1234',
                    revisions=None, next_revision=None, actual_iterations=None,
                    actual_hash='sha256'):
    """Known cryptographic fixture, never a subject implementation.

    Nonces are deterministic and distinct ONLY for this trusted test fixture.
    Incorrect primitive options exist solely to construct negative evidence.
    """
    values = values or {}
    revisions = revisions if revisions is not None else {name: i + 1 for i, name in enumerate(sorted(values))}
    next_revision = next_revision if next_revision is not None else max(revisions.values(), default=0) + 1
    key = hashlib.pbkdf2_hmac(actual_hash, passphrase.encode('utf-8'), salt,
                             iterations if actual_iterations is None else actual_iterations, dklen=32)
    cipher = AESGCM(key)
    entries = {}
    for i, name in enumerate(sorted(values), 1):
        nonce = i.to_bytes(12, 'big')
        sealed = cipher.encrypt(nonce, canonical(values[name]), value_aad(name, revisions[name]))
        entries[name] = {'modified_at': revisions[name], 'nonce': encode(nonce),
                         'ciphertext': encode(sealed[:-16]), 'tag': encode(sealed[-16:])}
    core = {'format': FORMAT, 'version': VERSION, 'kdf': {'algorithm': KDF, 'iterations': iterations, 'salt': encode(salt)},
            'cipher': CIPHER, 'next_revision': next_revision, 'entries': entries}
    nonce = (len(entries) + 1).to_bytes(12, 'big')
    tag = cipher.encrypt(nonce, b'', AUTH_PREFIX + canonical(core))
    return canonical(dict(core, auth={'nonce': encode(nonce), 'tag': encode(tag)}))
