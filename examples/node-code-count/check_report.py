"""Reconcile LLMRT's archived v6 report and per-file CSV without network access."""

from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import zlib

from check_totals import csv_rows, require

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / 'llmrt-v6'


def load(directory):
    hashes = json.loads((HERE / 'v6-record.json').read_bytes())['publicFiles']['sha256']
    report = (directory / 'REPORT.md').read_bytes()
    require(sha256(report).hexdigest() == hashes['REPORT.md'], 'REPORT.md: SHA-256 mismatch')
    with gzip.open(directory / 'counts.csv.gz', 'rb') as stream:
        ledger = stream.read(10_000_000)  # Bound expansion; the pinned file is 9,325,536 bytes.
    require(sha256(ledger).hexdigest() == hashes['counts.csv'], 'counts.csv: SHA-256 mismatch')
    return report.decode('utf-8'), ledger


def table(report, title):
    """Read the single pipe table under an exact v6 heading, not arbitrary Markdown."""
    _, heading, tail = report.partition(f'\n## {title}\n')
    require(heading, f'missing table: {title}')
    rows = [line for line in tail.partition('\n## ')[0].splitlines() if line.startswith('|')]
    require(len(rows) > 2, f'empty table: {title}')
    for row in rows[2:]:
        yield tuple(value.strip().strip('*') for value in row[1:-1].split('|'))


def reconcile(report, ledger):
    headlines, components, shared = Counter(), Counter(), Counter()
    pins = set()
    count = 0
    for row in csv_rows(ledger):
        count += 1
        network, lines = row['network'], int(row['code_lines'])
        require(lines >= 0 and row['status'] in ('counted', 'skipped'), f'invalid row {count}')
        if network != 'Shared':
            pins.add((network, row['component'], row['repo'], row['commit']))
        if row['status'] == 'skipped':
            require(not lines, f'skipped row {count} has credit')
            continue
        headlines[network] += lines
        components[network, row['component'], row['repo'], row['commit'], row['language']] += lines
        if network == 'Shared' and lines:
            # A network can refer to the same shared file through multiple components.
            for name in {ref.split('/', 1)[0] for ref in row['shared_components'].split(';')}:
                shared[name] += lines

    total = sum(headlines.values())
    expected = [(name, str(n)) for name, n in headlines.items()]
    expected.append(('Overall unique total', str(total)))
    require(sorted(table(report, 'Headline totals')) == sorted(expected), 'headline totals disagree')

    groups = list(table(report, 'Network component breakdown'))
    require({row[:4] for row in groups} == pins, 'repository pins disagree')
    groups.extend(('Shared', *row) for row in table(report, 'Shared component breakdown'))
    # The Markdown tables omit zero totals. The separate JSON summary retains them.
    positive = [(*key, str(n)) for key, n in components.items() if n > 0]
    require(sorted(groups) == sorted(positive), 'component/language counts disagree')

    once = headlines.pop('Shared')
    require(set(shared) <= set(headlines), 'unknown shared reference')
    footprints = [(name, str(n), str(shared[name]), str(n + shared[name]))
                  for name, n in headlines.items()]
    require(sorted(table(report, 'Network footprint (unique + shared references)')) == sorted(footprints),
            'network footprints disagree')
    return count, len(pins), len(headlines), sum(headlines.values()), once, total


def main():
    try:
        rows, pins, networks, exclusive, shared, total = reconcile(*load(ARCHIVE))
    except (OSError, EOFError, zlib.error, ValueError, TypeError, KeyError, csv.Error) as error:
        print(f'Check failed: {error}', file=sys.stderr)
        return 1
    print('LLMRT v6: REPORT.md and decompressed counts.csv match the recorded SHA-256 digests.')
    print(f'{rows:,} ledger rows; {pins} repository pins; {networks} network totals and footprints match.')
    print(f'{exclusive:,} exclusive + {shared:,} shared once = {total:,} unique lines.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
