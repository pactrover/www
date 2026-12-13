"""Check LLMRT v6 paths and available hashes against three local, pinned Git trees."""

import argparse
import csv
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import zlib

from check_report import ARCHIVE, load
from check_totals import csv_rows, require

# Network -> component, GitHub repository, commit. These are not floating refs.
PINS = {
    'Atto': ('Atto node', 'attocash/node', '471c73c9eeef911a2d43beaa4c776dd58affae47'),
    'Nano': ('Nano Node', 'nanocurrency/nano-node', '0d8eea4524b8da626cbab50c286c48eae25c76a9'),
    'Kaspa': ('Rusty Kaspa', 'kaspanet/rusty-kaspa', '01b532e8b553523216471682649693af92f0fd16'),
}
# The only Shared group involving these pins. The first path is stored under
# Shared instead of under Kaspa. The other two have their own skipped rows.
SHARED = (('Kaspa', 'daemon/src/cpu_miner/native.rs'),
          ('Kaspa', 'daemon/src/kaspad/native.rs'),
          ('Nano', 'nano/store/typed_iterator.cpp'))


def index_ledger(rows):
    paths = {name: {} for name in PINS}
    markers = set()
    shared_files = ';'.join(f'{PINS[name][0]}:{path}' for name, path in SHARED)
    for row in rows:
        name, path, digest = row['network'], row['file'], row['content_sha256']
        if name == 'Shared' and row['component'] == 'Shared: Nano Node + Rusty Kaspa':
            name, representative = SHARED[0]
            require(path == representative and row['reason'] == 'shared_component',
                    'wrong Shared representative')
        elif name in PINS:
            component, repo, commit = PINS[name]
            require((row['component'], row['repo'], row['commit']) ==
                    (component, 'https://github.com/' + repo, commit), f'{name}: wrong pin')
            require((name, path) != SHARED[0], 'representative must come from Shared')
        else:
            continue
        if path == '.count_commit':
            require(name not in markers and row['reason'] == 'exclude:.count_commit' and
                    row['status'] == 'skipped' and row['code_lines'] == '0' and not digest,
                    f'{name}: unexpected .count_commit row')
            markers.add(name)
            continue
        require(path not in paths[name], f'{name}: duplicate path {path}')
        if (name, path) in SHARED:
            require(row['shared_files'] == shared_files and row['code_lines'] == '0' and
                    digest == sha256(b'\n').hexdigest(), f'{name}: unexpected shared row {path}')
        if not digest:
            require(row['status'] == 'skipped' and row['code_lines'] == '0',
                    f'{name}: missing digest for {path}')
        paths[name][path] = digest
    require(markers == set(PINS), 'missing .count_commit marker')
    require(all(path in paths[name] for name, path in SHARED), 'missing shared path')
    return paths


def git(repo, *args, data=b''):
    # Use the local object database, not checkout filters, replace refs or a remote.
    return subprocess.check_output(
        ['git', '--no-replace-objects', f'--git-dir={repo}', *args], input=data,
        env=dict(os.environ, GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1'))


def check_tree(repo, commit, expected):
    blobs = {}
    links = 0
    for entry in git(repo, 'ls-tree', '-rz', '--full-tree', commit).split(b'\0'):
        if not entry:
            continue
        header, raw_path = entry.split(b'\t', 1)
        mode, kind, oid = header.split()
        if mode == b'160000' and kind == b'commit':
            links += 1
            continue
        path = raw_path.decode('utf-8')
        require(kind == b'blob' and path not in blobs, f'{repo}: unexpected entry {path!r}')
        blobs[path] = oid
    missing = blobs.keys() - expected.keys()
    extra = expected.keys() - blobs.keys()
    if missing:
        raise ValueError(f'{repo}: Git path missing from ledger: {min(missing)!r}')
    if extra:
        raise ValueError(f'{repo}: ledger path missing from Git: {min(extra)!r}')

    # One cat-file process per repository. Send only object IDs from the tree.
    hashed = [path for path in expected if expected[path]]
    ids = b''.join(blobs[path] + b'\n' for path in hashed)
    batch = BytesIO(git(repo, 'cat-file', '--batch', data=ids))
    for path in hashed:
        header = batch.readline().split()
        require(len(header) == 3 and header[:2] == [blobs[path], b'blob'],
                f'{repo}: missing or unexpected blob for {path!r}')
        size = int(header[2])
        body = batch.read(size)
        require(len(body) == size and batch.read(1) == b'\n', f'{repo}: truncated blob {path!r}')
        require(sha256(body).hexdigest() == expected[path], f'{repo}: SHA-256 mismatch: {path!r}')
    require(not batch.read(1), f'{repo}: extra batch output')
    return len(blobs), len(hashed), len(blobs) - len(hashed), links


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='parent of atto.git, nano.git and kaspa.git')
    args = parser.parse_args()
    try:
        _, ledger = load(ARCHIVE)
        paths = index_ledger(csv_rows(ledger))
        results = {name: check_tree(args.directory / (name.lower() + '.git'), pin, paths[name])
                   for name, (_, _, pin) in PINS.items()}
    except (OSError, EOFError, zlib.error, ValueError, TypeError, KeyError, csv.Error,
            subprocess.CalledProcessError) as error:
        print(f'Check failed: {error}', file=sys.stderr)
        return 1
    for name, (total, matched, path_only, links) in results.items():
        print(f'{name}: {total:,} blob paths; {matched:,} SHA-256 matches; '
              f'{path_only:,} path only; {links} gitlinks outside scope.')
    print('Nano / Rusty Kaspa: all three shared paths match one LF byte (zero code lines).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
