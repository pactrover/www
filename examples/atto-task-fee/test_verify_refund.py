from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_refund as refund


EVIDENCE = Path(__file__).with_name('refund-evidence.json')
CLOUD_EVIDENCE = EVIDENCE.with_name('n8n-cloud-refund-evidence.json')


class SavedRefundTests(unittest.TestCase):
    def run_saved(self, path, *args):
        out = StringIO()
        with (patch.object(refund.native, 'read', side_effect=AssertionError('unexpected public GET')),
              patch.object(refund.native, 'transaction', side_effect=AssertionError('unexpected block GET')),
              patch('sys.argv', ['verify_refund.py', '--evidence-file', str(path), '--tamper-checks', *args]),
              redirect_stdout(out)):
            refund.main()
        return json.loads(out.getvalue())

    def test_public_fixture_replays_without_gets(self):
        result = self.run_saved(EVIDENCE)
        self.assertEqual(result['task_state'], 'CANCELLED')
        self.assertEqual(result['fee_paid_atomic'], '400000000000')
        self.assertEqual(result['refund_credited_atomic'], '400000000000')
        self.assertEqual(result['native_signatures_verified'], 6)
        self.assertEqual(len(result['rejected_tamper_checks']), 5)
        self.assertIs(result['signed_platform_refund_statement_checked'], False)

    def test_cloud_refund_checks_both_account_predecessors_without_gets(self):
        result = self.run_saved(CLOUD_EVIDENCE, '--case', 'n8n-cloud')
        self.assertEqual(result['task_state'], 'CANCELLED')
        self.assertEqual(result['fee_paid_atomic'], '20000000000')
        self.assertEqual(result['refund_credited_atomic'], '20000000000')
        self.assertEqual(result['refund_credit_block_timestamp_utc'], '2026-12-07T19:03:14.860000+00:00')
        self.assertEqual(result['native_signatures_verified'], 8)
        self.assertIn('wrong refund predecessor', result['rejected_tamper_checks'])
        self.assertEqual(len(result['rejected_tamper_checks']), 5)
        self.assertIs(result['signed_platform_refund_statement_checked'], False)

    def test_cloud_bundle_does_not_fall_back_to_default_case(self):
        with self.assertRaisesRegex(ValueError, 'wrong refund evidence block set'):
            self.run_saved(CLOUD_EVIDENCE)

    def test_same_amount_from_a_different_sender_is_not_the_refund(self):
        case = refund.CASES['n8n-cloud']
        task, txs = refund.load_evidence(case, CLOUD_EVIDENCE)
        blocks = {name: tx['block'] for name, tx in txs.items()}
        # Isolate the account-pair check: keep the refund SEND and its predecessor internally consistent.
        changed_key = refund.native.flip_hex(blocks['refund_send']['publicKey'])
        for name in ('refund_send', case.refund_send_prior):
            blocks[name] = dict(blocks[name], publicKey=changed_key)
        with self.assertRaisesRegex(ValueError, 'refund does not reverse the fee accounts'):
            refund.check_refund(case, task, blocks)

    def test_missing_file_never_falls_back_to_live(self):
        with self.assertRaises(FileNotFoundError):
            self.run_saved(EVIDENCE.with_suffix('.not-present'))

    def test_partial_bundle_never_falls_back_to_live(self):
        bundle = json.loads(EVIDENCE.read_bytes())
        del bundle['transactions']['refund_receive']
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'partial.json'
            path.write_text(json.dumps(bundle), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'wrong refund evidence block set'):
                self.run_saved(path)