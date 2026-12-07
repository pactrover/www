import copy
from email.message import Message
from typing import Any
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import receipt_coverage as coverage

RECEIPT = coverage.RECEIPT
TASK_ID = '722bb017-f0f5-4085-8360-3521ba37c19d'
UNKNOWN_ID = 'cb40328b-3078-4e43-815e-045b471d5b3e'
TASK_URL = f'{RECEIPT["API"]}/v1/tasks/{TASK_ID}/receipt'
UNKNOWN_URL = f'{RECEIPT["API"]}/v1/tasks/{UNKNOWN_ID}/receipt'
BUNDLE = coverage.EXAMPLES / 'atto-receipt-offline' / 'website-qa.json'


class ReceiptCoverageTest(unittest.TestCase):
    def setUp(self):
        bundle = RECEIPT['offline_reader'](BUNDLE)
        self.envelope = copy.deepcopy(bundle(TASK_URL))
        self.key = copy.deepcopy(bundle(RECEIPT['KEY']))
        self.calls = []
        self.unknown_status = 404
        self.row: dict[str, Any] = {'task': {'taskId': TASK_ID, 'state': 'COMPLETED', 'asset': 'ATTO',
                             'grossAtomic': self.envelope['content']['grossAtomic']},
                    'receipt': {'receiptId': self.envelope['receiptId'], 'outcome': 'ACCEPTED',
                                'createdAt': self.envelope['createdAt']}}
        self.unknown = copy.deepcopy(self.row)
        self.unknown['task']['taskId'] = UNKNOWN_ID
        self.unknown['receipt'] = None

    def load(self, url):
        self.calls.append(url)
        if url == UNKNOWN_URL:
            exc = HTTPError(url, self.unknown_status, 'test', Message(), None)
            exc.close()  # The real verifier's HTTP reader closes the response before raising.
            raise exc
        return {TASK_URL: self.envelope, RECEIPT['KEY']: self.key}[url]

    def test_signed_receipt_and_missing_receipt_are_distinct(self):
        by_id = {row['taskId']: row for row in coverage.inspect_rows([self.unknown, self.row], self.load)}
        self.assertEqual(self.calls, [UNKNOWN_URL, TASK_URL, RECEIPT['KEY']])
        self.assertEqual(by_id[TASK_ID]['evidence'], 'marketplace_signature_verified')
        self.assertEqual(by_id[TASK_ID]['receiptSha256'], self.envelope['contentSha256'])
        self.assertEqual(by_id[UNKNOWN_ID]['evidence'], 'no_public_receipt')
        self.assertEqual(by_id[UNKNOWN_ID]['receiptHttpStatus'], 404)
        self.assertIsNone(by_id[UNKNOWN_ID]['receiptId'])
        self.assertIsNone(by_id[UNKNOWN_ID]['outcome'])

    def test_signed_receipt_without_summary_can_be_checked(self):
        self.row['receipt'] = None
        row, = coverage.inspect_rows([self.row], self.load)
        self.assertFalse(row['historyReceiptSummary'])
        self.assertEqual(row['evidence'], 'marketplace_signature_verified')

    def test_auth_error_and_summary_with_404_fail(self):
        for status, summary in ((403, None), (404, self.row['receipt']), (429, None)):
            with self.subTest(status=status, summary=summary):
                self.unknown_status = status
                self.unknown['receipt'] = summary
                with self.assertRaises(HTTPError):
                    coverage.inspect_rows([self.unknown], self.load)

    def test_signed_summary_conflict_fails(self):
        self.row['receipt']['createdAt'] = '2026-01-01T00:00:00Z'
        with self.assertRaisesRegex(ValueError, 'does not match history summary'):
            coverage.inspect_rows([self.row], self.load)

    def test_signed_budget_conflict_fails(self):
        self.row['task']['grossAtomic'] = '0'
        with self.assertRaisesRegex(ValueError, 'does not match history asset/budget'):
            coverage.inspect_rows([self.row], self.load)

    def test_tampered_signature_fails(self):
        signature = self.envelope['signatureBase64']
        self.envelope['signatureBase64'] = ('A' if signature[0] != 'A' else 'B') + signature[1:]
        with self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
            coverage.inspect_rows([self.row], self.load)

    def test_duplicate_task_fails(self):
        with self.assertRaisesRegex(ValueError, 'duplicate ID'):
            coverage.inspect_rows([self.row, self.row], self.load)

    def test_pagination_keeps_completed_filter(self):
        with patch.dict(coverage.DISCOVERY, get_page=lambda collection, params: (collection, params)):
            self.assertEqual(coverage.completed_page('task-history', {'limit': 2, 'cursor': '_A'}),
                             ('task-history', {'state': 'COMPLETED', 'limit': 2, 'cursor': '_A'}))


if __name__ == '__main__':
    unittest.main()
