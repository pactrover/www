"""Synthetic regression inputs; no third-party downloads."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from compare_revisions import compare, index, load_v5
from test_breakdown import fixture


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.before, self.manifest, summary = fixture()
        header, *rows = self.before['counts.csv'].splitlines()
        self.before['counts.csv'] = b'\n'.join([header + b',reason', *(row + b',' for row in rows)]) + b'\n'
        self.before['summary.json'] = json.dumps(summary).encode()
        self.after = self.before.copy()
        self.after['counts.csv'] = self.before['counts.csv'].replace(
            b',b.rs,5,counted,h2,,,\n', b',b.rs,0,skipped,,,,test_path:b.rs\n')
        self.after_manifest = deepcopy(self.manifest)
        self.after_manifest['measurement_date'] = '2026-01-02T00:00:00Z'
        self.after['summary.json'] = self.after_summary(summary)

    def after_summary(self, summary):
        summary['measurement_date'] = self.after_manifest['measurement_date']
        summary['network_totals']['A'] = 4
        summary['network_footprint']['A'].update(unique=4, footprint=7)
        summary.update(network_unique_total=4, overall_unique_total=7)
        del summary['component_totals'][1]
        summary['component_unique_totals'][1]['code_lines'] = 0
        summary['component_footprint'][1].update(unique=0, footprint=3)
        del summary['language_totals']['rust']
        return json.dumps(summary).encode()

    def run_compare(self):
        return compare(self.before, self.manifest, self.after, self.after_manifest)

    def test_file_exclusion_explains_the_entire_change(self):
        self.assertEqual(self.run_compare(), (5, 2, [12, 7], [('A', 'b.rs', 5, 'test_path:b.rs')]))

    def test_ledger_row_order_is_not_identity(self):
        header, *rows = self.after['counts.csv'].splitlines(keepends=True)
        self.after['counts.csv'] = header + b''.join(reversed(rows))
        self.assertEqual(self.run_compare()[3], [('A', 'b.rs', 5, 'test_path:b.rs')])

    def test_duplicate_key_cannot_be_silently_overwritten(self):
        raw = self.before['counts.csv']
        with self.assertRaisesRegex(ValueError, 'duplicate ledger key'):
            index(raw + raw.splitlines(keepends=True)[1])

    def test_renamed_excluded_file_is_not_the_same_key(self):
        self.after['counts.csv'] = self.after['counts.csv'].replace(b',b.rs,', b',c.rs,')
        with self.assertRaisesRegex(ValueError, 'file keys differ'):
            self.run_compare()

    def test_changed_counted_row_is_not_reported_as_an_exclusion(self):
        self.after['counts.csv'] = self.after['counts.csv'].replace(b',h1,', b',different,')
        with self.assertRaisesRegex(ValueError, 'not a counted-to-skipped change'):
            self.run_compare()

    def test_different_manifest_with_same_pins_is_rejected(self):
        self.after_manifest['repositories'][0]['language'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'repository manifests differ'):
            self.run_compare()

    def test_wrong_bytes_fail_before_reconciling(self):
        with TemporaryDirectory() as directory:
            (Path(directory) / 'counts.csv').write_bytes(b'wrong data')
            with self.assertRaisesRegex(ValueError, 'v5/counts.csv: SHA-256 mismatch'):
                load_v5(Path(directory))


if __name__ == '__main__':
    unittest.main()
