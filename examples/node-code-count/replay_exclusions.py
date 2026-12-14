"""Check whether three exclusions explain LLMRT's entire v5 → v6 CSV change."""

import argparse
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import sys
import zlib

from check_report import ARCHIVE, load
from check_totals import csv_rows, require
from compare_revisions import V5_HASHES

# Path -> (v6 exclusion type, v5 code_lines, v5 content_sha256). Data from
# LLMRT's public counts.csv at 2bf211180427d0c57ab3d0bc5c62588508940938.
EXCLUSIONS = {
    'chainio/mocks.go': ('test_path', 29,
                         'dfafb5da7505b3c17beb7187bb206d9cb797b4526fef04ea11e61f908581bed6'),
    'htlcswitch/mock.go': ('test_path', 894,
                            'decbe040ab076fb4e25f45ed52d774df16d9d9d3d0eeb132d584f61118b4feaa'),
    'tdutils/td/utils/date.h': ('bundled_upstream', 5379,
                                'b696bbf71a5035abb4d406e5d5171d83f3781c49d7b5a397da268eb77a3aaf0f'),
}


def recount(directory, path):
    """Only for the three exact files above. Not a Go or C++ parser."""
    _, expected, digest = EXCLUSIONS[path]
    with (directory / path).open('rb') as stream:
        data = stream.read(300_000)  # Largest pinned file is 207,525 bytes.
    actual = sha256(data).hexdigest()
    require(actual == digest, f'{path}: source SHA-256 mismatch')
    require(b'/*' not in data, f'{path}: block comments unsupported')
    lines = sum(bool(line.strip()) and not line.lstrip().startswith(b'//')
                for line in data.splitlines())
    require(lines == expected, f'{path}: counted {lines} lines, expected {expected}')
    return lines, actual


def restore(ledger, sources=None):
    """Rebuild the earlier CSV in memory and require its pre-existing digest."""
    reader = csv_rows(ledger)
    output = StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator='\r\n')
    writer.writeheader()
    restored = {}
    total = 0
    for row in reader:
        path = row['file']
        total += int(row['code_lines'])
        if path in EXCLUSIONS:
            require(path not in restored, f'duplicate exclusion: {path}')
            reason, lines, digest = EXCLUSIONS[path]
            require((row['status'], row['code_lines'], row['reason'], row['content_sha256']) ==
                    ('skipped', '0', f'{reason}:{path}', ''), f'wrong v6 exclusion: {path}')
            if sources is not None:
                lines, digest = recount(sources, path)
            row.update(status='counted', code_lines=str(lines), reason='included',
                       content_sha256=digest)
            restored[path] = lines
        writer.writerow(row)
    require(restored.keys() == EXCLUSIONS.keys(), 'missing exclusion')
    earlier = output.getvalue().encode('utf-8')
    require(sha256(earlier).hexdigest() == V5_HASHES['counts.csv'],
            'reconstructed v5 counts.csv: SHA-256 mismatch')
    return earlier, total, restored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sources', type=Path, help='also hash and recount three local source files')
    args = parser.parse_args()
    try:
        _, ledger = load(ARCHIVE)
        earlier, total, restored = restore(ledger, args.sources)
    except (OSError, EOFError, zlib.error, ValueError, TypeError, KeyError, csv.Error) as error:
        print(f'Replay failed: {error}', file=sys.stderr)
        return 1
    print('Local source hashes and counts match.' if args.sources is not None else
          'Using recorded rows; source files not checked.')
    for path, lines in restored.items():
        print(f'{path}: {lines:,} lines removed')
    removed = sum(restored.values())
    print(f'v5 {total + removed:,} - {removed:,} = v6 {total:,} unique lines.')
    print(f'Reconstructed v5 counts.csv ({len(earlier):,} bytes) matches the pinned SHA-256.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
