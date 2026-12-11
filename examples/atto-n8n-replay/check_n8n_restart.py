#!/usr/bin/env python3
"""Replay a successful bounded Atto Account Entry into the published SQLite sink."""
import argparse
import base64
from contextlib import closing
import hashlib
import http.cookiejar
import http.server
import json
import os
from pathlib import Path
import queue
import secrets
import socket
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
import time
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request
import uuid

from sink import SinkServer, initialize

ADDRESS = 'atto://abc3hnmmeymblahov7axsecg2vhoykcux5kquii6enrhmedx2zmqzgttv633e'
KEY = '45B3B58C26181580EEAFC1791046D54EEC2854BF550A211E2362761077D6590C'
PACKAGE_SHA512 = '+14gdG8HysEE7pGif8wKmffLhjyoRgArCIFJI6ZfL87pg7ttVcBgBrkcB5XRadUjKfLv7GbIrzU484orDdgW0g=='


def entry(height):
    return (json.dumps(dict(hash=f'{height:064X}', algorithm='V1', publicKey=KEY,
                            height=str(height), blockType='RECEIVE', subjectAlgorithm='V1',
                            subjectPublicKey=KEY, previousBalance=str(height - 1),
                            balance=str(height), timestamp=1704616009211 + height)) + '\n').encode()


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def wait_for(fn, label, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if value := fn():
                return value
        except (URLError, TimeoutError, ConnectionResetError, sqlite3.OperationalError):
            pass
        time.sleep(0.15)
    raise TimeoutError(label)


class Fixture(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, body, content_type='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != f'/accounts/{KEY}/entries/stream' or self.headers.get('Authorization'):
            return self.send_error(404)
        params = parse_qs(url.query)
        start = params.get('fromHeight', [''])[0]
        end = params.get('toHeight', [''])[0]
        self.server.arrivals.put((start, end))
        if (start, end) != ('1', '1'):
            return self.send_error(400)
        self.reply(entry(1), content_type='application/x-ndjson')


def run(n8n, tarball, out):
    with tarball.open('rb') as data:
        digest = base64.b64encode(hashlib.file_digest(data, 'sha512').digest()).decode('ascii')
    require(digest == PACKAGE_SHA512, 'not the pinned 0.5.0 npm tarball')
    with tempfile.TemporaryDirectory(prefix='n8n-replay-', dir=out) as folder:
        work = Path(folder)
        version = subprocess.check_output([str(n8n), '--version'], text=True, timeout=30, cwd=work,
                                          env={'HOME': str(work), 'PATH': os.environ['PATH']}).strip()
        require(version == '2.49.9', 'expected n8n 2.49.9')
        install = work / '.n8n/nodes/node_modules/@attocash'
        install.mkdir(parents=True)
        with tarfile.open(tarball) as archive:
            for entry in archive.getmembers():
                require(entry.name.startswith('package/') and not (entry.issym() or entry.islnk()), 'unexpected npm tarball path')
            archive.extractall(install, filter='data')
        package = install / 'package'
        manifest = json.loads((package / 'package.json').read_text())
        require((manifest['name'], manifest['version']) == ('@attocash/n8n-nodes-atto', '0.5.0'), 'expected the pinned npm release')
        package.rename(install / 'n8n-nodes-atto')
        (work / 'tmp').mkdir()
        sink_db = work / 'sink.sqlite'
        initialize(sink_db)
        with http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fixture) as server, SinkServer(sink_db, 0) as sink:
            server.arrivals = queue.Queue()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            sink_thread = threading.Thread(target=sink.serve_forever, daemon=True)
            thread.start()
            sink_thread.start()
            fixture = f'http://127.0.0.1:{server.server_port}'
            sink_url = f'http://127.0.0.1:{sink.server_port}/record'
            with socket.socket() as app_port, socket.socket() as broker_port:
                app_port.bind(('127.0.0.1', 0))
                broker_port.bind(('127.0.0.1', 0))
                port = app_port.getsockname()[1]
                broker = broker_port.getsockname()[1]
            local_n8n = f'http://127.0.0.1:{port}'
            client = build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar()))
            env = dict(PATH=os.environ['PATH'], HOME=str(work), N8N_USER_FOLDER=str(work),
                       TMPDIR=str(work / 'tmp'), NODE_COMPILE_CACHE=str(out / 'compile-cache'),
                       N8N_LISTEN_ADDRESS='127.0.0.1', N8N_PORT=str(port), N8N_HOST='127.0.0.1',
                       N8N_SECURE_COOKIE='false', N8N_DIAGNOSTICS_ENABLED='false',
                       N8N_VERSION_NOTIFICATIONS_ENABLED='false', N8N_TEMPLATES_ENABLED='false',
                       N8N_RUNNERS_MODE='external', N8N_RUNNERS_AUTH_TOKEN=secrets.token_hex(24),
                       N8N_RUNNERS_BROKER_PORT=str(broker), EXECUTIONS_MODE='regular', EXECUTIONS_DATA_SAVE_ON_SUCCESS='all')
            proc = None

            def start(step):
                nonlocal proc
                with (out / f'n8n-{step}.log').open('wb') as log:
                    proc = subprocess.Popen([str(n8n), 'start'], cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT)

                def ready():
                    require(proc.poll() is None, f'n8n exited; see n8n-{step}.log')
                    with client.open(local_n8n + '/healthz/readiness', timeout=1) as r:
                        return r.status == 200

                wait_for(ready, 'n8n not ready', timeout=75)

            def stop():
                if proc and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                        raise
                    require(proc.returncode == 0, f'graceful exit expected, got {proc.returncode}')

            def post(path, body):
                req = Request(local_n8n + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
                with client.open(req, timeout=8) as r:
                    return json.load(r)['data']

            def state(expected_statuses):
                with closing(sqlite3.connect(work / '.n8n/database.sqlite')) as db:
                    statuses = [r[0] for r in db.execute('SELECT status FROM execution_entity WHERE workflowId=? ORDER BY id', (workflow['id'],))]
                    raw, = db.execute('SELECT staticData FROM workflow_entity WHERE id=?', (workflow['id'],)).fetchone()
                    heights = json.loads(raw or '{}').get('node:Atto Trigger', {}).get('attoCursor', {}).get('heights', {})
                require('error' not in statuses, ('execution failed', statuses))
                if statuses != expected_statuses:
                    return None
                with closing(sqlite3.connect(sink_db)) as db:
                    effects = list(db.execute('SELECT address, height FROM received ORDER BY rowid'))
                return dict(executions=statuses, storedRows=effects, savedHeight=heights.get(ADDRESS))

            def next_stream(expected_start):
                start_at, stop_at = server.arrivals.get(timeout=25)
                require((start_at, stop_at) == (expected_start, '1'), (start_at, stop_at))
                return dict(fromHeight=start_at, toHeight=stop_at)

            try:
                start('initial')
                post('/rest/owner/setup', {'email': 'fixture@example.invalid', 'firstName': 'Replay', 'lastName': 'Fixture',
                                           'password': 'aA1!' + secrets.token_hex(18)})
                cred = post('/rest/credentials', dict(name='Loopback fixture only', type='attoApi', data={'nodeUrl': fixture}))
                trigger = dict(name='Atto Trigger', type='@attocash/n8n-nodes-atto.attoTrigger', id=str(uuid.uuid4()),
                               typeVersion=1, position=[0, 0], credentials={'attoApi': {'id': cred['id'], 'name': cred['name']}},
                               parameters={'event': 'accountEntry', 'queryMode': 'manual', 'addresses': ADDRESS,
                                           'fromHeight': '1', 'toHeight': '1', 'resumeOnActivation': True})
                record = dict(name='Record effect', type='n8n-nodes-base.httpRequest', id=str(uuid.uuid4()), typeVersion=4.5,
                            position=[250, 0], parameters={'method': 'POST', 'url': sink_url, 'sendBody': True,
                                'specifyBody': 'json', 'jsonBody': '={{ JSON.stringify({address: $json.address, height: $json.height}) }}',
                                'options': {'timeout': 10000}})
                record['onError'] = 'stopWorkflow'
                nodes = [trigger, record]
                connections = {'Atto Trigger': {'main': [[{'node': 'Record effect', 'type': 'main', 'index': 0}]]}}

                workflow = post('/rest/workflows', dict(name='Bounded Atto replay fixture', settings={}, nodes=nodes,
                                connections=connections))
                activated = post(f"/rest/workflows/{workflow['id']}/activate", {'versionId': workflow['versionId']})
                require(activated['active'] is True, 'workflow not active')
                first_request = next_stream('1')
                first = wait_for(lambda: state(['success']), 'unexpected first execution')
                require(first['storedRows'] == [(ADDRESS, '1')] and first['savedHeight'] is None, first)
                stop()
                require(state(['success']) == first, 'orderly shutdown changed persisted state')
                start('restart')
                second_request = next_stream('1')
                second = wait_for(lambda: state(['success', 'success']), 'unexpected replay execution')
                require(second['storedRows'] == first['storedRows'], second)
                stop()
                require(server.arrivals.empty(), 'unexpected extra stream request')
                print(json.dumps(dict(n8nVersion=version, attoNodeVersion='0.5.0', resumeOnReactivation=True, initialRequest=first_request,
                                      firstCompleted=first, restartRequest=second_request, afterReplay=second), indent=2))
            finally:
                try:
                    stop()
                finally:
                    server.shutdown()
                    sink.shutdown()
                    thread.join(timeout=3)
                    sink_thread.join(timeout=3)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--n8n', required=True, type=Path, help='local n8n 2.49.9 executable')
    p.add_argument('--tarball', required=True, type=Path, help='npm pack output for @attocash/n8n-nodes-atto@0.5.0')
    p.add_argument('--out', required=True, type=Path, help='directory for diagnostic logs')

    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    run(args.n8n.resolve(), args.tarball.resolve(), args.out.resolve())
