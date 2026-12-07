#!/usr/bin/env python3
"""Compare the exact published v5 and v6 ledgers without rerunning the count."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import check_breakdown
import check_totals
from check_totals import require

V5_HASHES = {
    'counts.csv': '3e10319655447c23f6522825f379e96e151bb54d44ef044c975d40e6ed25f07d',
    'shared.csv': '48694c05732537e0ea188cfe3d73962c55cf9347ec3ca72fd76ed4a254ed29c8',
    'summary.json': '87f92d039ee950b789f4beb6c84329e3a5e71cd9b3652ad3579968776daf7162',
    'manifest.json': '6042481f22c30e7d31a759beca886cb47225073ceb171f2a8e2eb8d2f3fcc741',
}
ROW_KEY = (*check_breakdown.PIN, 'file')


def load_v5(directory):
    files = {}
    for name, digest in V5_HASHES.items():
        data = (directory / name).read_bytes()
        require(sha256(data).hexdigest() == digest, f'v5/{name}: SHA-256 mismatch')
        files[name] = data
    return files, json.loads(files.pop('manifest.json'))


def index(raw):
    result = {}
    for row in check_totals.csv_rows(raw):
        key = tuple(row[field] for field in ROW_KEY)
        require(key not in result, f'duplicate ledger key {key!r}')
        result[key] = row
    return result


def compare(v5, manifest5, v6, manifest6):
    for files, manifest in ((v5, manifest5), (v6, manifest6)):
        check_breakdown.check(files, manifest)
    require(manifest5['repositories'] == manifest6['repositories'], 'repository manifests differ')
    require(v5['shared.csv'] == v6['shared.csv'], 'shared ledgers differ')

    before, after = index(v5['counts.csv']), index(v6['counts.csv'])
    require(before.keys() == after.keys(), 'file keys differ between revisions')
    changes = []
    for key in sorted(before):
        old, new = before[key], after[key]
        if old == new:
            continue
        lines = int(old['code_lines'])
        require(old['status'] == 'counted' and lines > 0 and
                new['status'] == 'skipped' and int(new['code_lines']) == 0,
                f'not a counted-to-skipped change: {key!r}')
        changes.append((key[0], key[-1], lines, new['reason']))

    totals = [json.loads(files['summary.json'])['overall_unique_total'] for files in (v5, v6)]
    require(totals[0] - totals[1] == sum(row[2] for row in changes),
            'removed lines do not account for the difference in totals')
    return len(before), len(manifest5['repositories']), totals, changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('v5_directory', type=Path)
    parser.add_argument('v6_directory', type=Path)
    args = parser.parse_args()
    try:
        rows, pins, (before, after), changes = compare(*load_v5(args.v5_directory),
                                                       *check_breakdown.load(args.v6_directory))
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        print(f'Comparison failed: {error}', file=sys.stderr)
        return 1
    print(f'{rows:,} file keys and {pins} repository pins in both revisions; shared ledger identical.')
    print(f'{before:,} → {after:,} unique lines ({before - after:,} fewer across {len(changes)} files).')
    for network, file, lines, reason in changes:
        print(f'{network}\t{file}\t-{lines:,}\t{reason.split(":", 1)[0]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
