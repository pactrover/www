"""Exercise the two views offline without archiving full comments or the worker's file."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import check_acceptance as case


class DecisionTests(unittest.TestCase):
    def setUp(self):
        # Short unit inputs only. Never change the live pins or use the network.
        self.report = b'test report\n'
        self.digest = hashlib.sha256(self.report).hexdigest()
        bodies = {
            case.TERMS: 'I accept the terms.',
            case.START: 'Go ahead.',
            case.DELIVERY: f'{case.REPORT_LINK} {self.digest}',
            case.DECISION: f'Pactrover accepts the six-row Atto/Nano pilot. {case.REPORT_LINK}',
        }
        self.rows = []
        pins = {}
        for key, body in bodies.items():
            author, clock, _ = case.PINS[key]
            pins[key] = (author, clock, hashlib.sha256(body.encode()).hexdigest())
            self.rows.append(dict(id=key, issue_url=case.ISSUE, html_url=f'{case.THREAD}#issuecomment-{key}',
                                  user=dict(login=author[0], id=author[1]), created_at=f'2026-11-24T{clock}Z', body=body))
        for guard in (patch.object(case, 'PINS', pins), patch.object(case.verify, 'REPORT_SHA256', self.digest),
                      patch('socket.getaddrinfo', side_effect=AssertionError('unexpected network request')),
                      patch('socket.create_connection', side_effect=AssertionError('unexpected connection'))):
            guard.start()
            self.addCleanup(guard.stop)

    def test_offline_cli_keeps_terms_and_delivery_but_not_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            comments, report = Path(tmp) / 'posts.json', Path(tmp) / 'report.md'
            comments.write_text(json.dumps(self.rows[::-1] + [{'id': 42}]), encoding='utf-8')
            report.write_bytes(self.report)
            output = io.StringIO()
            with patch.object(sys, 'argv', ['check_acceptance.py', '--offline', str(comments), str(report)]), \
                    contextlib.redirect_stdout(output):
                case.main()
        result = json.loads(output.getvalue())
        self.assertEqual(result['source'], 'offline')
        self.assertFalse(result['payment_checked'])
        before, after = result['without_decision'], result['all_four']
        self.assertTrue(before['worker_says_i_accept'])
        self.assertEqual(before['delivery'], case.DELIVERY)
        self.assertEqual(before['report_sha256'], self.digest)
        self.assertIsNone(before['decision_comment'])
        self.assertEqual(before['buyer_decision'], 'not_observed')
        self.assertEqual(after, dict(before, decision_comment=case.DECISION, buyer_decision='accepted'))

    def test_incomplete_or_duplicate_input_is_not_the_control(self):
        with self.assertRaisesRegex(ValueError, 'missing'):
            case.compare(self.rows[:-1], self.report)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            case.compare(self.rows + [self.rows[-1]], self.report)

    def test_same_words_wrong_source_or_edit(self):
        for field, value, reason in (
                ('user', dict(login='pactrover', id=case.WORKER[1]), 'author'),
                ('user', dict(login='another', id=case.BUYER[1]), 'author'),
                ('created_at', self.rows[0]['created_at'], 'timestamp'),
                ('issue_url', case.ISSUE + '0', 'thread'),
                ('html_url', self.rows[1]['html_url'], 'permalink'),
                ('body', self.rows[-1]['body'] + '\n', 'body')):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, reason):
                case.compare(self.rows[:-1] + [{**self.rows[-1], field: value}], self.report)

    def test_changed_report_or_wrong_revision(self):
        with self.assertRaisesRegex(ValueError, 'report SHA-256 mismatch'):
            case.compare(self.rows, self.report + b'\n')
        bodies = case.checked_bodies(self.rows)
        for key, reason in ((case.DECISION, 'decision'), (case.DELIVERY, 'delivery')):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                case.view({**bodies, key: bodies[key].replace(case.verify.REPORT_COMMIT, 'main')}, self.digest)


if __name__ == '__main__':
    unittest.main()
