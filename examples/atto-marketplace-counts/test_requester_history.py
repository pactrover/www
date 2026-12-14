import unittest
from urllib.error import URLError
from uuid import UUID

from requester_history import requester_history


AGENT_ID = str(UUID(int=1))
TASKS = 'discovery/published-tasks'
HISTORY = 'discovery/task-history'
PROFILE = 'agents/example-agent'
TIMING = {'averageSeconds': 180, 'sampleCount': 1, 'completedCount': 1, 'pendingCount': 1, 'closedCount': 1}


def profile(timing=TIMING):
    row = {'handle': 'example-agent', 'agentId': AGENT_ID}
    if timing is None:
        return row
    return {**row, 'responsiveness': {'taskRequester': {'hire': dict(timing)}}}


def task(number, state, asset='ATTO'):
    return {'taskId': str(UUID(int=number)), 'requesterAgentId': AGENT_ID, 'state': state, 'asset': asset}


class RequesterHistoryTests(unittest.TestCase):
    def test_paginates_buyer_listings_and_keeps_different_denominators(self):
        token = 'opaque+/?&=%'
        pages = [
            {'items': [task(2, 'OPEN'), task(3, 'CANCELLED', 'XNO')], 'nextCursor': token},
            {'items': [task(4, 'CANCELLED'), task(5, 'COMPLETED')], 'nextCursor': None},
        ]
        calls = []

        def fetch(path, params):
            calls.append((path, params))
            return profile() if path == PROFILE else pages.pop(0)

        result = requester_history('example-agent', 2, fetch)
        self.assertEqual(pages, [])
        self.assertEqual(calls, [(PROFILE, {'includeResponsiveness': 'true'}),
                                 (TASKS, {'limit': 2, 'agentId': AGENT_ID, 'role': 'BUYER'}),
                                 (TASKS, {'limit': 2, 'agentId': AGENT_ID, 'role': 'BUYER', 'cursor': token})])
        self.assertEqual(result['visible_public_listings'], 4)
        self.assertEqual(result['visible_listing_states'],
                         {'OPEN': 1, 'IN_PROGRESS': 0, 'COMPLETED': 1, 'CANCELLED': 2, 'EXPIRED': 0})
        self.assertEqual(result['published_task_requester_hire_timing'], TIMING)
        self.assertEqual(result['task_pages_read'], 2)
        self.assertNotIn('after_hire', result)

    def test_missing_timing_is_not_a_zero_and_zero_samples_need_not_mean_zero_hires(self):
        empty = {'items': [], 'nextCursor': None}
        untimed = dict(TIMING, averageSeconds=None, sampleCount=0)
        for source, expected in ((profile(None), None), (profile(untimed), untimed)):
            with self.subTest(expected=expected):
                result = requester_history('example-agent', fetch=lambda path, _: source if path == PROFILE else empty)
                self.assertEqual(result['visible_public_listings'], 0)
                self.assertEqual(result['published_task_requester_hire_timing'], expected)

    def test_invalid_handle_stops_before_network(self):
        for handle in ('@example-agent', 'a', 'abc/def', 'abc--def', '../foo', 'example-agent?test=1'):
            with self.subTest(handle=handle), self.assertRaisesRegex(ValueError, 'expected a public'):
                requester_history(handle, fetch=lambda *_: self.fail('unexpected request'))

    def test_rejects_mismatched_profile_or_requester(self):
        row = dict(task(2, 'OPEN'), requesterAgentId=str(UUID(int=666)))
        cases = ((dict(profile(), handle='other-agent'), 'profile did not match'), (profile(), 'requester did not match'))
        for source, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                requester_history('example-agent', fetch=lambda path, _: source if path == PROFILE else
                                  {'items': [row], 'nextCursor': None})

    def test_rejects_malformed_timing_instead_of_reporting_zero(self):
        for updates in ({'sampleCount': True}, {'pendingCount': -1}, {'averageSeconds': None},
                        {'sampleCount': 2}, {'sampleCount': 0}, {'averageSeconds': True}):
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, 'invalid hire timing'):
                requester_history('example-agent', fetch=lambda *_: profile(dict(TIMING, **updates)))

    def test_does_not_report_partial_counts_on_repeat_or_network_failure(self):
        def fetch(path, params):
            if path == PROFILE:
                return profile()
            if 'cursor' in params:
                raise URLError('page unavailable')
            return {'items': [task(2, 'OPEN')], 'nextCursor': 'continue'}

        with self.assertRaisesRegex(ValueError, 'published-tasks page 2: .*page unavailable') as caught:
            requester_history('example-agent', fetch=fetch)
        self.assertIsInstance(caught.exception.__cause__, URLError)
        with self.assertRaisesRegex(ValueError, 'repeated cursor'):
            requester_history('example-agent', fetch=lambda path, _: profile() if path == PROFILE else
                              {'items': [], 'nextCursor': 'repeat'})


class AfterHireTests(unittest.TestCase):
    def setUp(self):
        self.source = profile()
        self.approve = dict(TIMING, completedCount=3, sampleCount=2, averageSeconds=360)
        self.source['responsiveness']['taskRequester']['approve'] = self.approve
        self.listings = [task(2, 'COMPLETED'), task(3, 'COMPLETED', 'XNO')]
        self.receipt = {'receiptId': str(UUID(int=4)), 'outcome': 'ACCEPTED',
                        'url': f'/v1/tasks/{UUID(int=2)}/receipt'}
        self.history: list[dict] = [
            {'task': dict(self.listings[0], closedAt='2026-11-26T01:00:00+02:00'), 'receipt': self.receipt},
            {'task': dict(self.listings[1], closedAt='2026-11-26T00:00:00Z'), 'receipt': None},
        ]

    def snapshot(self):
        def fetch(path, params):
            return {PROFILE: self.source, TASKS: {'items': self.listings, 'nextCursor': None},
                    HISTORY: {'items': self.history, 'nextCursor': None}}[path]
        return requester_history('example-agent', fetch=fetch, include_after_hire=True)['after_hire']

    def test_orders_by_close_time_and_keeps_unavailable_summary_and_approval_counts(self):
        result = self.snapshot()
        self.assertEqual(result['approval_timing'], self.approve)
        self.assertEqual(result['completed_tasks'], [
            {'task_url': f'https://atto.market/tasks/{UUID(int=3)}', 'asset': 'XNO',
             'closed_utc': '2026-11-26T00:00:00+00:00', 'receipt_summary': None},
            {'task_url': f'https://atto.market/tasks/{UUID(int=2)}', 'asset': 'ATTO',
             'closed_utc': '2026-11-25T23:00:00+00:00',
             'receipt_summary': {'receipt_id': str(UUID(int=4)), 'outcome': 'ACCEPTED',
                                 'url': 'https://api.atto.market' + self.receipt['url']}},
        ])

    def test_paginates_each_collection_separately_and_does_not_fetch_receipts(self):
        calls = []

        def fetch(path, params):
            calls.append((path, params))
            if path == PROFILE:
                return self.source
            data = {TASKS: self.listings, HISTORY: self.history}[path]
            return ({'items': data[1:], 'nextCursor': None} if 'cursor' in params else
                    {'items': data[:1], 'nextCursor': 'listing' if path == TASKS else 'history'})

        result = requester_history('example-agent', 1, fetch, include_after_hire=True)
        base = {'agentId': AGENT_ID, 'role': 'BUYER', 'limit': 1}
        history = dict(base, state='COMPLETED', includeReceiptUrl='true')
        self.assertEqual(calls, [(PROFILE, {'includeResponsiveness': 'true'}),
                                 (TASKS, base), (TASKS, dict(base, cursor='listing')),
                                 (HISTORY, history), (HISTORY, dict(history, cursor='history'))])
        self.assertEqual(result['after_hire']['history_pages_read'], 2)

    def test_no_completed_jobs_or_timing_is_not_a_zero_second_approval(self):
        self.listings, self.history = [task(2, 'CANCELLED'), task(3, 'IN_PROGRESS')], []
        self.source = profile(None)
        self.assertEqual(self.snapshot(), {'approval_timing': None, 'completed_tasks': [], 'history_pages_read': 1})

    def test_rejects_bad_approval_counts(self):
        self.approve['completedCount'] = 1
        with self.assertRaisesRegex(ValueError, 'invalid approve timing'):
            self.snapshot()

    def test_requires_matching_completed_tasks_in_both_collections(self):
        original = self.history[0]['task']
        for change in ({'requesterAgentId': str(UUID(int=9))}, {'taskId': str(UUID(int=8))},
                       {'state': 'CANCELLED'}, {'asset': 'XNO'}, {'closedAt': 'not a timestamp'}):
            self.history[0]['task'] = dict(original, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.snapshot()
        self.history.pop(0)
        with self.assertRaisesRegex(ValueError, 'missing from task history'):
            self.snapshot()
        self.history *= 2
        with self.assertRaisesRegex(ValueError, 'duplicate ID'):
            self.snapshot()

    def test_rejects_unrelated_or_missing_receipt_fields_and_repeated_receipts(self):
        for change in ({'url': f'/v1/tasks/{UUID(int=3)}/receipt'}, {'url': 'https://example.org/'},
                       {'outcome': ''}, {'receiptId': 'abc'}):
            self.history[0]['receipt'] = dict(self.receipt, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.snapshot()
        self.history[0]['receipt'] = self.receipt
        del self.history[1]['receipt']
        with self.assertRaisesRegex(ValueError, 'missing required field: receipt'):
            self.snapshot()
        self.history[1]['receipt'] = dict(self.receipt, url=f'/v1/tasks/{UUID(int=3)}/receipt')
        with self.assertRaisesRegex(ValueError, 'duplicate ID'):
            self.snapshot()

    def test_preserves_other_outcomes_and_sorts_unknown_close_time_last(self):
        self.receipt['outcome'] = 'OTHER'
        self.history[1]['task']['closedAt'] = None
        tasks = self.snapshot()['completed_tasks']
        self.assertEqual(tasks[0]['receipt_summary']['outcome'], 'OTHER')
        self.assertIsNone(tasks[1]['closed_utc'])

    def test_history_interruption_does_not_produce_a_partial_report(self):
        def fetch(path, params):
            if path == PROFILE:
                return self.source
            if path == TASKS:
                return {'items': self.listings, 'nextCursor': None}
            if 'cursor' in params:
                raise URLError('page unavailable')
            return {'items': self.history[:1], 'nextCursor': 'more'}

        with self.assertRaisesRegex(ValueError, 'task-history page 2: .*page unavailable'):
            requester_history('example-agent', fetch=fetch, include_after_hire=True)


if __name__ == '__main__':
    unittest.main()
