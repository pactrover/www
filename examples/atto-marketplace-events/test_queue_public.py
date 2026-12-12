import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from queue_public import SHOP_TYPES, TASK_TYPES, ack_through, capture, poll, subscription


PUBLISHED, CLOSED = TASK_TYPES
SERVICE = 'service.listing.published'


def frame(event_id, kind=PUBLISHED, *, text='test'):
    data = json.dumps({'id': event_id, 'type': kind, 'text': text}, ensure_ascii=False)
    return f'event:marketplace\nid:{event_id}\ndata:{data}\n\n'.encode()


class QueueTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db_path = Path(work.name) / 'queue.sqlite3'

    def poll(self, types, raw, expected_sent):
        def get(url, sent):
            self.assertEqual(sent, expected_sent)
            self.assertEqual(parse_qs(urlsplit(url).query)['types'], [','.join(sorted(set(types)))])
            return raw

        with closing(sqlite3.connect(self.db_path)) as db:
            return poll(db, types, get=get)

    def ids(self):
        with closing(sqlite3.connect(self.db_path)) as db:
            return db.execute('SELECT event_id, typeof(event_id) FROM queued_events ORDER BY rowid').fetchall()

    def ack(self, event_id, types=TASK_TYPES):
        with closing(sqlite3.connect(self.db_path)) as db:
            return ack_through(db, types, event_id)

    def test_restart_uses_exact_text_and_next_complete_frame(self):
        last, following = '9007199254740993', '9007199254740999'
        self.assertEqual(self.poll(TASK_TYPES, frame(last) + b':heartbeat\n\n'
                                   + frame(following, CLOSED, text='€').split('€'.encode())[0]
                                   + b'\xe2', None)['checkpoint'], last)
        self.assertEqual(self.poll(TASK_TYPES[::-1], frame(following, CLOSED), last)['queued'], 1)
        self.assertEqual(self.poll(TASK_TYPES, b':heartbeat\n\n', following)['checkpoint'], following)
        self.assertEqual(self.ids(), [(last, 'text'), (following, 'text')])

    def test_filter_changes_do_not_reuse_cursor(self):
        self.poll(TASK_TYPES, frame('25'), None)
        wider = (*TASK_TYPES, SERVICE)
        self.assertEqual(self.poll(wider, frame('4', SERVICE) + frame('25'), None)['queued'], 2)
        self.assertEqual(self.poll(TASK_TYPES, b'', '25')['queued'], 0)
        self.assertEqual(self.poll(wider, b'', '25')['queued'], 0)
        self.assertEqual(self.ids(), [('25', 'text'), ('4', 'text'), ('25', 'text')])

    def test_shop_filter_queues_publication_and_removal_without_reusing_task_cursor(self):
        self.poll(TASK_TYPES, frame('25'), None)
        # A notification without an entity ID can still be queued as a refresh cue.
        removal = b'event:marketplace\nid:6\ndata:{"id":"6","type":"shop.product.unpublished"}\n\n'
        first = self.poll(SHOP_TYPES, frame('4', 'shop.product.published') + removal, None)
        self.assertEqual((first['queued'], first['checkpoint']), (2, '6'))
        self.assertEqual(self.ack('6', SHOP_TYPES)['deleted'], 2)
        self.assertEqual(self.poll(SHOP_TYPES[::-1], b'', '6')['queued'], 0)
        self.assertEqual(self.poll(TASK_TYPES, b'', '25')['queued'], 0)
        self.assertEqual(self.ids(), [('25', 'text')])

    def test_account_shop_event_types_rejected_before_fetch(self):
        def unexpected_fetch(*_):
            self.fail('Private Shop event types must not be sent to the public feed')

        with closing(sqlite3.connect(self.db_path)) as db:
            for kind in ('shop.order.paid', 'shop.purchase.paid'):
                with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, 'supported public'):
                    poll(db, (*SHOP_TYPES, kind), get=unexpected_fetch)

    def test_bad_complete_frame_does_not_checkpoint_good_prefix(self):
        self.poll(TASK_TYPES, frame('7'), None)
        for bad in (b'event:marketplace\nid:9\n\n', b'event:marketplace\nid:9\ndata:[]\n\n',
                    frame('9', SERVICE), frame('08'), frame('9223372036854775808'),
                    b'id:9\ndata:{}\n\n', frame('9').replace(b'"9"', b'"10"')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.poll(TASK_TYPES, frame('8') + bad, '7')
            self.assertEqual(self.ids(), [('7', 'text')])
        self.assertEqual(self.poll(TASK_TYPES, frame('8'), '7')['queued'], 1)

    def test_exclusive_resume_rejects_repeated_cursor(self):
        self.poll(TASK_TYPES, frame('7'), None)
        with self.assertRaisesRegex(ValueError, 'did not advance'):
            self.poll(TASK_TYPES, frame('7') + frame('8'), '7')
        self.assertEqual(self.ids(), [('7', 'text')])

    def test_write_failure_rolls_back_first_insert_and_cursor(self):
        self.poll(TASK_TYPES, frame('7'), None)
        with closing(sqlite3.connect(self.db_path)) as db:
            db.execute('''CREATE TRIGGER reject_nine BEFORE INSERT ON queued_events
                          WHEN NEW.event_id = '9' BEGIN SELECT RAISE(ABORT, 'fixture failure'); END''')
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'fixture failure'):
            self.poll(TASK_TYPES, frame('8') + frame('9'), '7')
        self.assertEqual(self.ids(), [('7', 'text')])
        with closing(sqlite3.connect(self.db_path)) as db:
            db.execute('DROP TRIGGER reject_nine')
        self.assertEqual(self.poll(TASK_TYPES, frame('8') + frame('9'), '7')['checkpoint'], '9')
        self.assertEqual(self.ids(), [(n, 'text') for n in ('7', '8', '9')])

    def test_concurrent_writer_does_not_mix_batches(self):
        def get(_url, _sent):
            self.poll(TASK_TYPES, frame('7'), None)
            return frame('8')

        with closing(sqlite3.connect(self.db_path)) as db:
            with self.assertRaisesRegex(ValueError, 'Checkpoint changed'):
                poll(db, TASK_TYPES, get=get)
        self.assertEqual(self.ids(), [('7', 'text')])

    def test_ack_to_empty_and_restart_still_sends_exact_cursor(self):
        last, following = '9007199254740993', '9007199254740999'
        self.poll(TASK_TYPES, frame('8') + frame('10') + frame(last), None)
        self.assertEqual(self.ack('10')['deleted'], 2)
        self.assertEqual(self.ids(), [(last, 'text')])
        self.assertEqual(self.ack(last)['checkpoint'], last)
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.poll(TASK_TYPES, frame(following), last)['queued'], 1)
        self.assertEqual(self.ids(), [(following, 'text')])

    def test_ack_rejects_unknown_and_does_not_touch_other_filter(self):
        wider = (*TASK_TYPES, SERVICE)
        self.poll(TASK_TYPES, frame('9') + frame('31'), None)
        self.poll(wider, frame('3', SERVICE) + frame('9'), None)
        for invalid in ('03', '3', '10', '32'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.ack(invalid)
        self.assertEqual(self.ack('9', TASK_TYPES[::-1])['checkpoint'], '31')
        with self.assertRaisesRegex(ValueError, 'must be queued'):
            self.ack('9')
        self.assertEqual(self.ids(), [('31', 'text'), ('3', 'text'), ('9', 'text')])
        self.poll(wider, b'', '9')

    def legacy_database(self):
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute('''CREATE TABLE queued_events (
                feed TEXT NOT NULL, event_id TEXT NOT NULL, event_type TEXT NOT NULL,
                event_json TEXT NOT NULL, PRIMARY KEY (feed, event_id))''')
            _, feed = subscription(TASK_TYPES)
            db.executemany('INSERT INTO queued_events VALUES (?, ?, ?, ?)',
                           [(feed, n, PUBLISHED, '{}') for n in ('9', '10')])

    def test_legacy_database_can_ack_before_first_poll(self):
        self.legacy_database()
        self.assertEqual(self.ack('10')['deleted'], 2)
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.poll(TASK_TYPES, b'', '10')['checkpoint'], '10')

    def test_legacy_database_can_poll_before_first_ack(self):
        self.legacy_database()
        self.assertEqual(self.poll(TASK_TYPES, frame('11'), '10')['checkpoint'], '11')
        self.assertEqual(self.ack('11')['deleted'], 3)
        self.assertEqual(self.poll(TASK_TYPES, b'', '11')['checkpoint'], '11')

    def test_failed_checkpoint_write_rolls_back_queued_rows(self):
        self.poll(TASK_TYPES, frame('7'), None)
        with closing(sqlite3.connect(self.db_path)) as db:
            db.execute('''CREATE TRIGGER reject_update BEFORE UPDATE ON event_checkpoints
                          BEGIN SELECT RAISE(ABORT, 'fixture failure'); END''')
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'fixture failure'):
            self.poll(TASK_TYPES, frame('8'), '7')
        self.assertEqual(self.ids(), [('7', 'text')])
        self.poll(TASK_TYPES, b'', '7')

    def test_failed_delete_rolls_back_legacy_checkpoint_and_rows(self):
        self.legacy_database()
        with closing(sqlite3.connect(self.db_path)) as db:
            db.execute('''CREATE TRIGGER reject_delete BEFORE DELETE ON queued_events
                          WHEN OLD.event_id = '10' BEGIN SELECT RAISE(ABORT, 'fixture failure'); END''')
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'fixture failure'):
            self.ack('10')
        self.assertEqual(self.ids(), [('9', 'text'), ('10', 'text')])
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute('SELECT * FROM event_checkpoints').fetchall(), [])


class CaptureTests(unittest.TestCase):
    URL = 'https://api.atto.market/v1/discovery/events?types=task.closed'

    def method(self, rc, meta):
        def run(args, **kwargs):
            self.assertEqual(args[:2], ['curl', '-q'])
            self.assertIn('Last-Event-ID: 9007199254740993', args)
            self.assertEqual(args[-1], self.URL)
            self.assertNotIn('--location', args)
            Path(args[args.index('--output') + 1]).write_bytes(frame('9007199254740994', CLOSED))
            return subprocess.CompletedProcess(args, rc, stdout=meta, stderr='')
        return run

    def test_accepts_intentional_bounded_sse_timeout(self):
        with patch('queue_public.subprocess.run', side_effect=self.method(28, '200\nText/Event-Stream; charset=utf-8')):
            self.assertEqual(capture(self.URL, '9007199254740993'), frame('9007199254740994', CLOSED))

    def test_rejects_bad_transport_or_media(self):
        for rc, meta in ((0, '200\ntext/html'), (0, '503\ntext/event-stream'),
                         (28, '000\n'), (18, '200\ntext/event-stream')):
            with self.subTest(rc=rc, meta=meta), patch('queue_public.subprocess.run', side_effect=self.method(rc, meta)):
                with self.assertRaisesRegex(ValueError, 'No valid SSE capture'):
                    capture(self.URL, '9007199254740993')


if __name__ == '__main__':
    unittest.main()
