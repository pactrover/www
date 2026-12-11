#!/usr/bin/env python3
"""Queue one bounded anonymous Marketplace discovery capture in local SQLite."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from reconcile import captured_frames

FEED = 'https://api.atto.market/v1/discovery/events'
TASK_TYPES = ('task.published', 'task.closed')
PUBLIC_TYPES = (*TASK_TYPES, 'service.listing.published', 'service.listing.closed')
MAX_BYTES = 1 << 20
CURSOR = re.compile(r'[1-9][0-9]{0,18}')
MAX_CURSOR = 9223372036854775807


def cursor_number(value):
    if not isinstance(value, str) or not CURSOR.fullmatch(value) or int(value) > MAX_CURSOR:
        raise ValueError('Expected a positive decimal Marketplace event ID in signed 64-bit range')
    return int(value)  # Only for comparison; preserve the wire text in SQLite and the header.


def capture(url, sent):
    headers = [] if sent is None else ['-H', f'Last-Event-ID: {sent}']
    with TemporaryDirectory() as directory:
        path = Path(directory) / 'public.sse'
        result = subprocess.run([
            'curl', '-q', '--proto', '=https', '--silent', '--no-buffer',
            '--max-time', '5', '--max-filesize', str(MAX_BYTES),
            '-H', 'Accept: text/event-stream', *headers, '--output', str(path),
            '--write-out', '%{http_code}\n%{content_type}', url,
        ], capture_output=True, text=True, timeout=8, check=False)
        status, _, media = result.stdout.partition('\n')
        if (result.returncode not in (0, 28) or status != '200'
                or media.split(';', 1)[0].strip().lower() != 'text/event-stream'):
            raise ValueError(f'No valid SSE capture (curl {result.returncode}, HTTP {status or "unknown"})')
        with path.open('rb') as body:
            raw = body.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('SSE capture exceeds the byte limit')
    return raw


def checkpoint(db, url):
    # IDs are canonical decimal text. Sort first by length, then lexically.
    row = db.execute('''SELECT event_id FROM queued_events WHERE feed = ?
                        ORDER BY length(event_id) DESC, event_id DESC LIMIT 1''', (url,)).fetchone()
    return row[0] if row is not None else None


def poll(db, types, *, get=capture):
    types = sorted(set(types))
    if not types or not set(types).issubset(PUBLIC_TYPES):
        raise ValueError('Select one or more task or service discovery event types')
    url = f'{FEED}?{urlencode({"types": ",".join(types)})}'
    db.execute('PRAGMA synchronous = FULL')
    db.execute('''CREATE TABLE IF NOT EXISTS queued_events (
        feed TEXT NOT NULL, event_id TEXT NOT NULL, event_type TEXT NOT NULL,
        event_json TEXT NOT NULL, PRIMARY KEY (feed, event_id))''')
    sent = checkpoint(db, url)
    last = sent
    low = 0 if sent is None else cursor_number(sent)
    raw = get(url, sent)
    rows = []
    for event in captured_frames(raw, strict=True):
        event_id, kind = event['id'], event.get('type')
        number = cursor_number(event_id)
        if number <= low:
            raise ValueError('Public event did not advance beyond the previous event or sent cursor')
        if kind not in types:
            raise ValueError('Public event type does not match the requested filter')
        rows.append((url, event_id, kind, json.dumps(event, ensure_ascii=False, allow_nan=False)))
        low, last = number, event_id

    # The latest committed queue row *is* the cursor: no second write can get ahead
    # of the queue. Do not hold a write lock while the network request is open.
    with db:
        db.execute('BEGIN IMMEDIATE')
        if checkpoint(db, url) != sent:
            raise ValueError('Checkpoint changed during capture; rerun from the current checkpoint')
        db.executemany('INSERT INTO queued_events VALUES (?, ?, ?, ?)', rows)
    return {'types': types, 'lastEventIdSent': sent, 'checkpoint': last, 'queued': len(rows)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, help='path to a dedicated local SQLite file')
    parser.add_argument('--types', nargs='+', choices=PUBLIC_TYPES, default=TASK_TYPES)
    args = parser.parse_args(argv)
    try:
        with closing(sqlite3.connect(args.database)) as db:
            report = poll(db, args.types)
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as error:
        print(f'No queue batch committed: {error}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
