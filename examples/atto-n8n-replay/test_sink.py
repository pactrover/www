from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from sink import SinkServer, initialize

ADDRESS = 'atto://abc3hnmmeymblahov7axsecg2vhoykcux5kquii6enrhmedx2zmqzgttv633e'
OTHER = 'atto://aac3xi3owlxfzxey2d6zht5pan3vksn4yqzysye7lffgifvfqjttrtpwyvcfe'


class SinkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'sink.sqlite'
        initialize(self.db)
        self.server = SinkServer(self.db, 0)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def send(self, height, address=ADDRESS):
        url = f'http://127.0.0.1:{self.server.server_port}/record'
        body = json.dumps({'address': address, 'height': height}).encode()
        request = Request(url, data=body, headers={'Content-Type': 'application/json'})
        with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)['inserted']

    def rows(self):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute('SELECT address, height FROM received ORDER BY rowid').fetchall()

    def test_repeat_is_a_success_without_an_extra_row(self):
        self.assertTrue(self.send('1'))
        self.assertFalse(self.send('1'))
        self.assertEqual(self.rows(), [(ADDRESS, '1')])

    def test_same_height_of_another_address_is_not_a_duplicate(self):
        self.assertTrue(self.send('2'))
        self.assertTrue(self.send('2', OTHER))
        self.assertEqual(self.rows(), [(ADDRESS, '2'), (OTHER, '2')])

    def test_height_strings_are_exact_and_numeric_inputs_are_rejected(self):
        heights = ('9007199254740992', '9007199254740993')
        for height in heights:
            self.assertTrue(self.send(height))
        for bad in (9007199254740993, '01', '0'):
            with self.subTest(value=bad), self.assertRaises(HTTPError) as error:
                self.send(bad)
            self.assertEqual(error.exception.code, 400)
            error.exception.close()
        self.assertEqual(self.rows(), [(ADDRESS, h) for h in heights])

    def test_database_failure_is_not_acknowledged(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER reject BEFORE INSERT ON received "
                       "BEGIN SELECT RAISE(ABORT, 'fixture failure'); END")
        with self.assertRaises(HTTPError) as error:
            self.send('3')
        self.assertEqual(error.exception.code, 503)
        error.exception.close()
        self.assertEqual(self.rows(), [])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('DROP TRIGGER reject')
        self.assertTrue(self.send('3'))

    def test_concurrent_deliveries_insert_once(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            inserted = list(pool.map(self.send, ['4'] * 4))
        self.assertEqual(sum(inserted), 1)
        self.assertEqual(self.rows(), [(ADDRESS, '4')])


if __name__ == '__main__':
    unittest.main()
