#!/usr/bin/env python3
"""Loopback-only SQLite sink for one Atto Account Entry stream."""

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3


def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS received (
            address TEXT NOT NULL, height TEXT NOT NULL,
            PRIMARY KEY (address, height)
        )""")


def record(path, event):
    if not isinstance(event, dict):
        raise ValueError('expected an event object')
    address, height = event.get('address'), event.get('height')
    if not isinstance(address, str) or not re.fullmatch(r'atto://[a-z2-7]{61}', address):
        raise ValueError('expected the Atto node\'s lowercase address string')
    if not isinstance(height, str) or not re.fullmatch(r'[1-9][0-9]*', height):
        raise ValueError('expected a canonical positive decimal height string')
    with closing(sqlite3.connect(path)) as db, db:
        inserted = db.execute(
            'INSERT INTO received VALUES (?, ?) ON CONFLICT(address, height) DO NOTHING',
            (address, height),
        ).rowcount == 1
    return inserted  # The transaction has committed before the caller acknowledges.


class SinkServer(ThreadingHTTPServer):
    def __init__(self, path, port):
        self.db_path = path
        super().__init__(('127.0.0.1', port), Sink)


class Sink(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != '/record':
            return self.send_error(404)
        if not isinstance(self.server, SinkServer):
            return self.send_error(503, 'No sink database')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 4096:
                raise ValueError('invalid body length')
            inserted = record(self.server.db_path, json.loads(self.rfile.read(length)))
        except (ValueError, RecursionError):
            return self.send_error(400, 'Expected a JSON event with address and height strings')
        except sqlite3.Error:
            return self.send_error(503, 'Could not commit event')
        body = json.dumps({'inserted': inserted}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True, help='SQLite file for this stream')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    initialize(args.db)
    with SinkServer(args.db, args.port) as server:
        print(f'Sink listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
