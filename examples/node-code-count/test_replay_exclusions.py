"""Offline controls for the v5 reconstruction; no upstream code required."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from check_report import ARCHIVE, load
from replay_exclusions import EXCLUSIONS, recount, restore


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.ledger = load(ARCHIVE)

    def test_recorded_rows_restore_the_pinned_file(self):
        with patch('socket.socket', side_effect=AssertionError('unexpected network call')):
            earlier, total, restored = restore(self.ledger)
        self.assertEqual(len(earlier), 9325664)
        self.assertEqual(sha256(earlier).hexdigest(),
                         '3e10319655447c23f6522825f379e96e151bb54d44ef044c975d40e6ed25f07d')
        self.assertEqual((total, sum(restored.values())), (3217656, 6302))
        self.assertEqual(sum(a != b for a, b in zip(self.ledger.splitlines(), earlier.splitlines())), 3)

    def test_unrelated_change_preserving_totals_fails_whole_file_check(self):
        changed = self.ledger.replace(b'.editorconfig', b'.editorConfig', 1)
        self.assertNotEqual(changed, self.ledger)
        with self.assertRaisesRegex(ValueError, 'reconstructed v5 counts.csv: SHA-256 mismatch'):
            restore(changed)

    def test_exclusions_must_be_present_once_and_skipped_for_the_right_reason(self):
        header, *rows = self.ledger.splitlines(keepends=True)
        row = next(r for r in rows if b',chainio/mocks.go,' in r)
        for data, reason in ((header + row, 'missing exclusion'),
                             (header + row + row, 'duplicate exclusion'),
                             (header + row.replace(b'test_path:', b'other:'), 'wrong v6 exclusion')):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                restore(data)

    def test_source_mode_never_substitutes_recorded_values_for_missing_files(self):
        with TemporaryDirectory() as directory, self.assertRaises(FileNotFoundError):
            restore(self.ledger, Path(directory))

    def test_recount_ignores_blank_and_full_comment_lines_but_checks_all_bytes(self):
        sample = b'  // note\n\t\nline // trailing comment\nlast\n'
        digest = sha256(sample).hexdigest()
        with TemporaryDirectory() as directory, patch.dict(EXCLUSIONS, {'example': ('test', 2, digest)}):
            file = Path(directory) / 'example'
            file.write_bytes(sample)
            self.assertEqual(recount(file.parent, file.name), (2, digest))
            file.write_bytes(sample.replace(b'note', b'edit'))
            with self.assertRaisesRegex(ValueError, 'source SHA-256 mismatch'):
                recount(file.parent, file.name)


if __name__ == '__main__':
    unittest.main()
