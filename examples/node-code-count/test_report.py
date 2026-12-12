"""Offline replay and negative controls for the two attributed v6 files."""

import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_report


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.ledger = check_report.load(check_report.ARCHIVE)

    def test_published_report_matches_csv_without_network(self):
        with patch('socket.socket', side_effect=AssertionError('unexpected network call')):
            self.assertEqual(check_report.reconcile(*check_report.load(check_report.ARCHIVE)),
                             (47199, 22, 20, 3172638, 45018, 3217656))

    def test_modified_report_rejected_before_ledger_lookup(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'REPORT.md').write_bytes(self.report.encode() + b' ')
            with self.assertRaisesRegex(ValueError, 'REPORT.md: SHA-256 mismatch'):
                check_report.load(Path(tmp))

    def test_gzip_with_changed_contents_rejected(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'REPORT.md').write_bytes(self.report.encode())
            (Path(tmp) / 'counts.csv.gz').write_bytes(gzip.compress(self.ledger[:100]))
            with self.assertRaisesRegex(ValueError, 'counts.csv: SHA-256 mismatch'):
                check_report.load(Path(tmp))

    def test_truncated_gzip_rejected(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'REPORT.md').write_bytes(self.report.encode())
            (Path(tmp) / 'counts.csv.gz').write_bytes(gzip.compress(self.ledger[:100])[:-3])
            with self.assertRaises(EOFError):
                check_report.load(Path(tmp))

    def test_arithmetic_checks_independent_of_digests(self):
        for original, changed, reason in (
            ('**3217656**', '**3217657**', 'headline totals'),
            ('| kotlin | 11180 |', '| kotlin | 11181 |', 'component/language'),
            ('| 43901 | 388818 |', '| 43901 | 388819 |', 'network footprints'),
            ('471c73c9eeef911a2d43beaa4c776dd58affae47', 'wrong-pin', 'repository pins'),
        ):
            with self.subTest(reason=reason):
                self.assertIn(original, self.report)
                with self.assertRaisesRegex(ValueError, reason):
                    check_report.reconcile(self.report.replace(original, changed, 1), self.ledger)


if __name__ == '__main__':
    unittest.main()
