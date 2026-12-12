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
SHOP_TYPES = ('shop.product.published', 'shop.product.unpublished')
PUBLIC_TYPES = (*TASK_TYPES, 'service.listing.published', 'service.listing.closed', *SHOP_TYPES)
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


def subscription(types):
    types = sorted(set(types))
    if not types or not set(types).issubset(PUBLIC_TYPES):
        raise ValueError('Select one or more supported public task, service or Shop event types')
    return types, f'{FEED}?{urlencode({"types": ",".join(types)})}'


def initialize(db):
    db.execute('PRAGMA synchronous = FULL')
    db.execute('''CREATE TABLE IF NOT EXISTS queued_events (
        feed TEXT NOT NULL, event_id TEXT NOT NULL, event_type TEXT NOT NULL,
        event_json TEXT NOT NULL, PRIMARY KEY (feed, event_id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS event_checkpoints (
        feed TEXT PRIMARY KEY NOT NULL, event_id TEXT NOT NULL)''')


def checkpoint(db, url):
    # Older databases kept only queue rows. Use the last one until the first
    # successful queueing or acknowledgement persists a separate checkpoint.
    return db.execute('''SELECT coalesce(
        (SELECT event_id FROM event_checkpoints WHERE feed = ?),
        (SELECT event_id FROM queued_events WHERE feed = ?
         ORDER BY length(event_id) DESC, event_id DESC LIMIT 1))''', (url, url)).fetchone()[0]


def save_checkpoint(db, url, last):
    db.execute('''INSERT INTO event_checkpoints (feed, event_id) VALUES (?, ?)
                  ON CONFLICT(feed) DO UPDATE SET event_id = excluded.event_id''', (url, last))


def ack_through(db, types, event_id):
    """Delete a caller-confirmed handled prefix, keeping the capture checkpoint."""
    cursor_number(event_id)
    types, url = subscription(types)
    initialize(db)
    with db:
        db.execute('BEGIN IMMEDIATE')
        last = checkpoint(db, url)
        target = db.execute('SELECT 1 FROM queued_events WHERE feed = ? AND event_id = ?',
                            (url, event_id)).fetchone()
        if target is None:
            raise ValueError('Acknowledgement ID must be queued for this exact subscription')
        if last is None or cursor_number(event_id) > cursor_number(last):
            raise ValueError('Acknowledgement ID is beyond the capture checkpoint')
        save_checkpoint(db, url, last)
        # Canonical decimal text sorts numerically by length, then lexically.
        removed = db.execute('''DELETE FROM queued_events WHERE feed = ?
                                AND (length(event_id), event_id) <= (?, ?)''',
                             (url, len(event_id), event_id)).rowcount
    return {'types': types, 'acknowledgedThrough': event_id, 'deleted': removed, 'checkpoint': last}


def poll(db, types, *, get=capture):
    types, url = subscription(types)
    initialize(db)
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

    # Move the cursor in the same commit as the rows; neither write can get
    # ahead of the other. Do not lock writers during the network request.
    with db:
        db.execute('BEGIN IMMEDIATE')
        if checkpoint(db, url) != sent:
            raise ValueError('Checkpoint changed during capture; rerun from the current checkpoint')
        db.executemany('INSERT INTO queued_events VALUES (?, ?, ?, ?)', rows)
        if rows:
            save_checkpoint(db, url, last)
    return {'types': types, 'lastEventIdSent': sent, 'checkpoint': last, 'queued': len(rows)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, help='path to a dedicated local SQLite file')
    parser.add_argument('--types', nargs='+', choices=PUBLIC_TYPES, default=TASK_TYPES)
    parser.add_argument('--ack-through', metavar='EVENT_ID',
                        help='local only: delete this subscription’s queued prefix through a handled ID')
    args = parser.parse_args(argv)
    try:
        with closing(sqlite3.connect(args.database)) as db:
            report = (ack_through(db, args.types, args.ack_through) if args.ack_through is not None
                      else poll(db, args.types))
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as error:
        print(f'No queue change committed: {error}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
