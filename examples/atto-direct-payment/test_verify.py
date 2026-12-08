"""Exercise the saved direct-payment replay without relying on live endpoints."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import verify


SAVED = Path(__file__).with_name('nova-craft-credit.json')


class OfflineTests(unittest.TestCase):
    def setUp(self):
        for name in ('verify.fetch_report', 'verify.native.read', 'verify.build_opener',
                     'socket.getaddrinfo', 'socket.create_connection'):
            guard = patch(name, side_effect=AssertionError('unexpected network access'))
            guard.start()
            self.addCleanup(guard.stop)

    def run_cli(self, path, *args):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['verify.py', '--offline-evidence', str(path), *args]), \
                contextlib.redirect_stdout(output):
            verify.main()
        return json.loads(output.getvalue())

    def run_mutation(self, mutate, reason):
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / 'snapshot.json'
            data = json.loads(SAVED.read_bytes())
            mutate(data)
            snapshot.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, reason):
                self.run_cli(snapshot)

    def test_exact_saved_credit_without_report(self):
        report = self.run_cli(SAVED, '--tamper-checks')
        self.assertEqual(report['evidence_mode'], 'offline')
        self.assertEqual(report['sender_debit_atomic'], 12_000_000_000_000)
        self.assertEqual(report['recipient_credit_atomic'], 12_000_000_000_000)
        self.assertTrue(report['matches_publicly_agreed_amount_and_recipient'])
        self.assertIsNone(report['report_sha256'])
        self.assertFalse(report['marketplace_receipt_checked'])
        self.assertFalse(report['independent_network_finality_checked'])
        self.assertEqual(len(report['rejected_tamper_checks']), 6)

    def test_missing_open_does_not_fall_back_to_node(self):
        self.run_mutation(lambda data: data['responses'].pop(
            f'{verify.native.NODE}/transactions/{verify.OPEN_HASH}'), 'missing saved transaction')

    def test_corrupted_open_signature_is_rejected(self):
        def mutate(data):
            tx = data['responses'][f'{verify.native.NODE}/transactions/{verify.OPEN_HASH}']
            tx['signature'] = verify.native.flip_hex(tx['signature'])
        self.run_mutation(mutate, 'Ed25519 verification failed')

    def test_wrong_schema_is_rejected(self):
        self.run_mutation(lambda data: data.update(schema='marketplace-work-receipt-v3'),
                          'unknown direct payment evidence schema')

    def test_incorrect_local_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / 'report.md'
            report.write_bytes(b'Not the pinned report.\n')
            with self.assertRaisesRegex(ValueError, 'report SHA-256 mismatch'):
                self.run_cli(SAVED, '--report-file', str(report))


if __name__ == '__main__':
    unittest.main()
