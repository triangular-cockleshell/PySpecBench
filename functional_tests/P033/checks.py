"""Logical metadata and independently authenticated format checks."""
from functional_tests.shared.jsonutil import json_equal


def listed_metadata(actual, input_data, workdir, args):
    entries = actual['result']['keys']
    assert json_equal([entry['key'] for entry in entries], sorted(set((entry['key'] for entry in entries))))
    if 'revisions' in args:
        assert json_equal({entry['key']: entry['modified_at'] for entry in entries}, args['revisions'])
    assert all(type(entry['modified_at']) is int and entry['modified_at'] >= 1 for entry in entries)
    assert all(type(entry['payload_size_bytes']) is int and entry['payload_size_bytes'] > 0 for entry in entries)


def actual_kdf_envelope(actual, input_data, workdir, args):
    from functional_tests.P033.format_oracle import decode, inspect_file
    declared = input_data.get('kdf') or {}
    iterations = declared.get('iterations')
    salt = declared.get('salt')
    observed = inspect_file(workdir, input_data['store_path'], input_data['passphrase'],
                            expected_values={}, expected_iterations=200000 if iterations is None else iterations,
                            expected_salt=None if salt is None else decode(salt, nonempty=True),
                            expected_next_revision=1)
    if salt is None: assert len(observed['salt']) == 16
