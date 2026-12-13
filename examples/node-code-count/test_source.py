"""Read the real saved ledger and exercise Git plumbing on a tiny local tree."""

from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from check_report import ARCHIVE, load
from check_source import SHARED, check_tree, git, index_ledger
from check_totals import csv_rows


class LedgerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, ledger = load(ARCHIVE)
        cls.rows = [r for r in csv_rows(ledger) if r['network'] in ('Atto', 'Kaspa', 'Nano')
                    or r['component'] == 'Shared: Nano Node + Rusty Kaspa']

    def test_paths_and_hash_coverage(self):
        paths = index_ledger(self.rows)
        self.assertEqual({name: (len(items), sum(map(bool, items.values())))
                          for name, items in paths.items()},
                         {'Atto': (315, 155), 'Nano': (874, 523), 'Kaspa': (1358, 972)})
        for name, path in SHARED:
            self.assertEqual(paths[name][path], sha256(b'\n').hexdigest())

    def test_shared_representative_required(self):
        with self.assertRaisesRegex(ValueError, 'missing shared path'):
            index_ledger(r for r in self.rows if r['network'] != 'Shared')

    def test_bad_rows_do_not_get_a_pass(self):
        source = next(r for r in self.rows if r['network'] == 'Atto' and r['status'] == 'counted')
        shared = next(r for r in self.rows if r['network'] == 'Shared')
        marker = next(r for r in self.rows if r['file'] == '.count_commit')
        for row, changes, message in (
                (source, {'commit': 'HEAD'}, 'wrong pin'),
                (source, {'content_sha256': ''}, 'missing digest'),
                (shared, {'shared_files': ''}, 'unexpected shared row'),
                (shared, {'code_lines': '1'}, 'unexpected shared row'),
                (marker, {'status': 'counted'}, 'unexpected .count_commit')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                index_ledger(dict(r, **changes) if r is row else r for r in self.rows)
        with self.assertRaisesRegex(ValueError, 'duplicate path'):
            index_ledger([*self.rows, source])


class LocalGitTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / 'local repo.git'
        subprocess.run(['git', 'init', '--bare', '-q', str(self.repo)], check=True)
        data = b'raw\r\n\x00bytes\n'
        oid = git(self.repo, 'hash-object', '-w', '--stdin', data=data).strip()
        entries = (b'100644 blob ' + oid + b'\twith\ttab\0' +
                   b'100755 blob ' + oid + b'\tother\0' +
                   b'160000 commit ' + b'1' * len(oid) + b'\tsubmodule\0')
        self.tree = git(self.repo, 'mktree', '-z', data=entries).decode().strip()
        self.expected = {'with\ttab': sha256(data).hexdigest(), 'other': ''}

    def test_raw_bytes_path_only_and_gitlink(self):
        self.assertEqual(check_tree(self.repo, self.tree, self.expected), (2, 1, 1, 1))

    def test_hash_and_both_path_directions(self):
        for expected, message in (
                ({**self.expected, 'with\ttab': sha256(b'').hexdigest()}, 'SHA-256 mismatch'),
                ({**self.expected, 'extra': ''}, 'missing from Git'),
                ({'with\ttab': self.expected['with\ttab']}, 'missing from ledger')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                check_tree(self.repo, self.tree, expected)


if __name__ == '__main__':
    unittest.main()
