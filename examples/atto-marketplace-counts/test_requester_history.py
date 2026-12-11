import unittest
from urllib.error import URLError
from uuid import UUID

from requester_history import requester_history


AGENT_ID = str(UUID(int=1))
TASKS = 'discovery/published-tasks'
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


if __name__ == '__main__':
    unittest.main()
