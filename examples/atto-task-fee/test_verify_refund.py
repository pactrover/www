from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_refund as refund


EVIDENCE = Path(__file__).with_name('refund-evidence.json')


class SavedRefundTests(unittest.TestCase):
    def run_saved(self, path):
        out = StringIO()
        with (patch.object(refund.native, 'read', side_effect=AssertionError('unexpected public GET')),
              patch.object(refund.native, 'transaction', side_effect=AssertionError('unexpected block GET')),
              patch('sys.argv', ['verify_refund.py', '--evidence-file', str(path), '--tamper-checks']),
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