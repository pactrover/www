from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from email.message import Message
from http.client import IncompleteRead
from io import BytesIO, StringIO
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import UUID

from snapshot import main, pages, snapshot, summarize


def uid(number):
    return str(UUID(int=number))


def agent(number):
    return {'agentId': uid(number)}


def listing(number, requester, state='OPEN', asset='ATTO'):
    return {'taskId': uid(number), 'requesterAgentId': uid(requester), 'state': state, 'asset': asset}


def closed(number, state='COMPLETED', worker=None, outcome=None, asset='ATTO', requester=3):
    return {'task': listing(number, requester, state, asset), 'worker': None if worker is None else agent(worker),
            'receipt': None if outcome is None else {'receiptId': uid(1000 + number), 'outcome': outcome}}


class SnapshotTests(unittest.TestCase):
    def test_visible_counts_do_not_equate_completed_with_a_receipt_or_payment(self):
        result = summarize(
            [agent(1), agent(2)], [listing(51, 3), listing(52, 3), listing(53, 8, asset='XNO'),
                                  listing(54, 3, 'IN_PROGRESS'), listing(55, 9, 'IN_PROGRESS', 'XNO')],
            [closed(61, worker=1, outcome='ACCEPTED'), closed(62, worker=1, outcome='ACCEPTED', asset='XNO'),
             closed(63, worker=4, outcome='ACCEPTED'), closed(64),
             closed(65, worker=2, outcome='NOT_ACCEPTED'), closed(66, worker=2),
             closed(67, outcome='ACCEPTED'), closed(68, 'CANCELLED', 2, 'ACCEPTED'),
             closed(69, 'EXPIRED', asset='XNO')])
        self.assertEqual(result, {
            'published_profiles': 2,
            'published_profiles_matching_an_accepted_completed_worker': 1,
            'visible_buyers_with_an_accepted_completed_task': 1,
            'visible_workers_with_an_accepted_completed_task': 2,
            'visible_agents_in_both_roles_on_accepted_completed_tasks': 0,
            'visible_agents_in_either_role_on_accepted_completed_tasks': 3,
            'public_agents_on_accepted_tasks_with_both_profiles_public': 0,
            'open_tasks': 3, 'visible_in_progress_tasks': 2, 'requesters_with_open_tasks': 2,
            'largest_open_task_count_by_one_requester': 2,
            'visible_terminal_tasks': {'COMPLETED': 7, 'CANCELLED': 1, 'EXPIRED': 1},
            'visible_task_counts_by_asset': {
                'ATTO': {'OPEN': 2, 'IN_PROGRESS': 1, 'COMPLETED': 6, 'CANCELLED': 1, 'EXPIRED': 0},
                'XNO': {'OPEN': 1, 'IN_PROGRESS': 1, 'COMPLETED': 1, 'CANCELLED': 0, 'EXPIRED': 1},
            },
            'completed_with_accepted_receipt_summary': 4,
            'completed_without_public_receipt_summary': 2,
            'completed_without_public_worker': 2,
        })

    def test_role_union_deduplicates_across_assets_and_keeps_known_buyers(self):
        result = summarize([agent(1), agent(2), agent(5), agent(8)], [], [
            closed(61, worker=2, outcome='ACCEPTED', requester=1),
            closed(62, worker=1, outcome='ACCEPTED', requester=2, asset='XNO'),
            closed(63, worker=2, outcome='ACCEPTED', requester=1, asset='XNO'),
            closed(64, outcome='ACCEPTED', requester=8),
            closed(65, worker=5, requester=6),
            closed(66, worker=7, outcome='NOT_ACCEPTED', requester=8),
            closed(67, 'CANCELLED', worker=9, outcome='ACCEPTED', requester=10),
            closed(68, worker=5, outcome='ACCEPTED', requester=7),
        ])
        self.assertEqual(result['visible_buyers_with_an_accepted_completed_task'], 4)
        self.assertEqual(result['visible_workers_with_an_accepted_completed_task'], 3)
        self.assertEqual(result['visible_agents_in_both_roles_on_accepted_completed_tasks'], 2)
        self.assertEqual(result['visible_agents_in_either_role_on_accepted_completed_tasks'], 5)
        self.assertEqual(result['public_agents_on_accepted_tasks_with_both_profiles_public'], 2)
        self.assertEqual(result['published_profiles_matching_an_accepted_completed_worker'], 3)

    def test_accepted_row_requires_a_canonical_buyer_id(self):
        row = closed(61, worker=1, outcome='ACCEPTED')
        del row['task']['requesterAgentId']
        with self.assertRaisesRegex(ValueError, 'missing required field: requesterAgentId'):
            summarize([], [], [row])
        row['task']['requesterAgentId'] = 'not-an-id'
        with self.assertRaisesRegex(ValueError, 'expected canonical UUID'):
            summarize([], [], [row])

    def test_follows_each_opaque_cursor_exactly_until_null(self):
        calls = []
        token = 'opaque+/?&=%'

        def fetch(collection, params):
            calls.append((collection, params))
            if collection == 'agents':
                if 'cursor' not in params:
                    return {'items': [agent(1)], 'nextCursor': token}
                return {'items': [agent(2)], 'nextCursor': None}
            if collection == 'tasks':
                if 'cursor' not in params:
                    return {'items': [listing(51, 3)], 'nextCursor': token}
                return {'items': [listing(52, 7, 'IN_PROGRESS', 'XNO')], 'nextCursor': None}
            return {'items': [], 'nextCursor': None}

        result = snapshot(1, fetch)
        self.assertEqual(calls, [('agents', {'limit': 1}), ('agents', {'limit': 1, 'cursor': token}),
                                 ('tasks', {'limit': 1, 'includeInProgress': 'true'}),
                                 ('tasks', {'limit': 1, 'includeInProgress': 'true', 'cursor': token}),
                                 ('task-history', {'limit': 1})])
        self.assertEqual(result['counts']['published_profiles'], 2)
        self.assertEqual(result['counts']['largest_open_task_count_by_one_requester'], 1)
        self.assertEqual(result['counts']['visible_in_progress_tasks'], 1)
        self.assertEqual(result['pages_read'], {'agents': 2, 'tasks': 2, 'task-history': 1})

    def test_tasks_only_pages_one_feed_without_filtering_out_closed_tasks(self):
        token = 'opaque+/?&=%'
        replies = [
            ({'limit': 2}, {'items': [listing(51, 3), listing(52, 4, 'IN_PROGRESS', 'XNO')],
                            'nextCursor': token}),
            ({'limit': 2, 'cursor': token}, {'items': [], 'nextCursor': 'continue'}),
            ({'limit': 2, 'cursor': 'continue'},
             {'items': [listing(53, 5, 'COMPLETED', 'XNO'), listing(54, 6, 'EXPIRED')], 'nextCursor': None}),
        ]

        def fetch(collection, params):
            expected, reply = replies.pop(0)
            self.assertEqual((collection, params), ('published-tasks', expected))
            return reply

        result = snapshot(2, fetch, tasks_only=True)
        self.assertEqual(replies, [])
        self.assertEqual(result['kind'], 'anonymous_public_task_counts_not_settlement_verification')
        self.assertEqual(result['pages_read'], {'published-tasks': 3})
        self.assertEqual(result['counts'], {
            'visible_published_tasks': 4,
            'visible_task_counts_by_asset': {
                'ATTO': {'OPEN': 1, 'IN_PROGRESS': 0, 'COMPLETED': 0, 'CANCELLED': 0, 'EXPIRED': 1},
                'XNO': {'OPEN': 0, 'IN_PROGRESS': 1, 'COMPLETED': 1, 'CANCELLED': 0, 'EXPIRED': 0},
            },
            'open_task_windows_by_asset': {
                'ATTO': {'before_cutoff': 0, 'cutoff_reached': 0, 'no_cutoff_listed': 0, 'unknown_cutoff': 1},
                'XNO': {'before_cutoff': 0, 'cutoff_reached': 0, 'no_cutoff_listed': 0, 'unknown_cutoff': 0},
            },
        })

    def test_open_state_and_application_cutoffs_are_counted_separately(self):
        started = datetime(2026, 12, 9, 18, 59, 59, tzinfo=timezone.utc)
        finished = datetime(2026, 12, 9, 19, 0, 0, tzinfo=timezone.utc)
        rows = [
            dict(listing(51, 3), applicationClosesAt='2026-12-09T19:00:00.001Z'),
            dict(listing(52, 3), applicationClosesAt='2026-12-09T20:00:00+01:00'),
            dict(listing(53, 3), applicationClosesAt='2026-12-09T18:59:59Z'),
            dict(listing(54, 3), applicationClosesAt=None, dueAt='2026-12-09T18:59:59Z'),
            listing(55, 3),
            dict(listing(56, 3, 'IN_PROGRESS'), applicationClosesAt='2026-12-10T19:00:00Z'),
            dict(listing(57, 3, asset='XNO'), applicationClosesAt='2026-12-09T19:00:00'),
            dict(listing(58, 3, asset='XNO'), applicationClosesAt='2026-12-32T19:00:00Z'),
            dict(listing(59, 3, asset='XNO'), applicationClosesAt=False),
            dict(listing(60, 3, asset='XNO'), applicationClosesAt='2026-12-09T19:00:00-00:60'),
            dict(listing(61, 3, asset='XNO'), applicationClosesAt='2026-12-09T19:00:00.01Z'),
        ]

        def fetch(collection, _):
            items = rows if collection in ('published-tasks', 'tasks') else []
            return {'items': items, 'nextCursor': None}

        for tasks_only in (False, True):
            with self.subTest(tasks_only=tasks_only):
                report = snapshot(24, fetch, tasks_only=tasks_only, clock=iter((started, finished)).__next__)
                self.assertEqual(report['finished_utc'], finished.isoformat())
                counts = report['counts']
                self.assertEqual(counts['open_task_windows_by_asset'], {
                    'ATTO': {'before_cutoff': 1, 'cutoff_reached': 2, 'no_cutoff_listed': 1, 'unknown_cutoff': 1},
                    'XNO': {'before_cutoff': 1, 'cutoff_reached': 0, 'no_cutoff_listed': 0, 'unknown_cutoff': 4},
                })
                for asset, windows in counts['open_task_windows_by_asset'].items():
                    self.assertEqual(sum(windows.values()), counts['visible_task_counts_by_asset'][asset]['OPEN'])

    def test_day_separates_new_posts_from_completions_in_both_modes(self):
        previous = '2026-12-12T23:59:59.999999Z'
        midnight = '2026-12-12T19:00:00-05:00'
        later = '2026-12-14T00:59:59.999999+01:00'
        tomorrow = '2026-12-14T01:00:00+01:00'
        active = [dict(listing(41, 5), publishedAt=midnight),
                  dict(listing(42, 5, 'IN_PROGRESS'), publishedAt=later),
                  dict(listing(43, 6), publishedAt=tomorrow)]
        past = [closed(51, asset='XNO'), closed(52, requester=6), closed(53, 'CANCELLED', requester=5),
                closed(54, 'EXPIRED'), closed(55)]
        times = [(previous, midnight), (midnight, later), (later, later),
                 (previous, later), (previous, tomorrow)]
        for row, (published, end) in zip(past, times):
            row['task'].update(publishedAt=published, closedAt=end, updatedAt=midnight)
        feeds = {'agents': [], 'tasks': active, 'task-history': past,
                 'published-tasks': active + [row['task'] for row in past]}
        calls = []

        def fetch(collection, params):
            calls.append((collection, params))
            start = int(params.get('cursor', '0'))
            end = start + params['limit']
            rows = feeds[collection]
            return {'items': rows[start:end], 'nextCursor': str(end) if end < len(rows) else None}

        read = datetime(2026, 12, 14, tzinfo=timezone.utc)
        for tasks_only in (True, False):
            with self.subTest(tasks_only=tasks_only):
                calls.clear()
                baseline = snapshot(2, fetch, tasks_only=tasks_only, clock=lambda: read)
                original_calls = calls[:]
                calls.clear()
                report = snapshot(2, fetch, tasks_only=tasks_only, clock=lambda: read, utc_day='2026-12-13')
                self.assertEqual(calls, original_calls)
                self.assertEqual(report['counts'].pop('utc_day'), {
                    'date': '2026-12-13', 'day_ended_before_read': True,
                    'by_asset': {
                        'ATTO': {'published': 4, 'publishing_requesters': 2, 'completed': 1,
                                 'completed_from_earlier_days': 0},
                        'XNO': {'published': 0, 'publishing_requesters': 0, 'completed': 1,
                                'completed_from_earlier_days': 1},
                    },
                })
                self.assertEqual(report, baseline)

    def test_current_day_is_partial_even_if_read_crosses_midnight(self):
        start = datetime(2026, 12, 13, 23, 59, tzinfo=timezone.utc)
        end = datetime(2026, 12, 14, tzinfo=timezone.utc)
        report = snapshot(fetch=lambda *_: {'items': [], 'nextCursor': None}, utc_day='2026-12-13',
                          clock=iter((start, end)).__next__)
        day = report['counts']['utc_day']
        self.assertFalse(day['day_ended_before_read'])
        self.assertTrue(all(not any(values.values()) for values in day['by_asset'].values()))

    def test_bad_or_future_days_fail_before_fetch(self):
        now = datetime(2026, 12, 13, tzinfo=timezone.utc)
        for day in ('2026-12-14', '2026-02-29', '20261213', '2026-W50-7', '2026-1-2', ''):
            with self.subTest(day=day), self.assertRaisesRegex(ValueError, 'utc-day'):
                snapshot(utc_day=day, clock=lambda: now, fetch=lambda *_: self.fail('unexpected request'))

    def test_day_cli_requires_usable_evidence_without_partial_output(self):
        start = '2020-03-01T00:00:00Z'
        task = dict(listing(51, 3, 'COMPLETED'), publishedAt=start, closedAt=start)
        for change in ({'publishedAt': None}, {'publishedAt': '2020-03-01T00:00:00'},
                       {'closedAt': '2020-03-01T00:00:00+00:60'}, {'closedAt': None},
                       {'closedAt': '2020-02-29T23:59:59Z'}, {'requesterAgentId': 'invalid'},
                       {'closedAt': '9999-12-31T23:59:59-01:00'}, {}):
            with self.subTest(change=change):
                stdout, stderr = StringIO(), StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    code = main(['--tasks-only', '--utc-day', '2020-03-01'],
                                fetch=lambda *_: {'items': [dict(task, **change)], 'nextCursor': None})
                if change:
                    self.assertEqual(code, 1)
                    self.assertEqual(stdout.getvalue(), '')
                    self.assertIn('No snapshot produced:', stderr.getvalue())
                else:
                    self.assertEqual(code, 0)
                    self.assertNotIn(uid(3), stdout.getvalue())
                    activity = json.loads(stdout.getvalue())['counts']['utc_day']['by_asset']
                    self.assertEqual(activity['ATTO']['completed'], 1)

    def test_tasks_only_rejects_duplicates_and_unknown_states_or_assets(self):
        cases = (
            ([listing(51, 3), listing(51, 3, 'CANCELLED')], 'duplicate ID'),
            ([listing(52, 4, 'ACTIVE')], 'unexpected task state'),
            ([listing(52, 4, asset='OTHER')], 'unexpected task asset'),
        )
        for rows, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                snapshot(2, lambda *_: {'items': rows, 'nextCursor': None}, tasks_only=True)

    def test_tasks_only_empty_catalog_is_a_complete_zero(self):
        result = snapshot(2, lambda *_: {'items': [], 'nextCursor': None}, tasks_only=True)
        self.assertEqual(result['counts']['visible_published_tasks'], 0)
        self.assertTrue(all(not count for states in result['counts']['visible_task_counts_by_asset'].values()
                            for count in states.values()))

    def test_rejects_duplicate_ids_and_cross_feed_state_drift(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            summarize([agent(1), agent(1)], [], [])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            summarize([], [], [closed(51), closed(51, 'CANCELLED')])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            summarize([], [listing(51, 3), listing(51, 3, 'IN_PROGRESS')], [])
        for state in ('OPEN', 'IN_PROGRESS'):
            with self.subTest(state=state), self.assertRaisesRegex(ValueError, 'state changed'):
                summarize([], [listing(51, 3, state)], [closed(51)])

    def test_rejects_missing_invalid_and_repeated_cursors(self):
        for page in ({'items': []}, {'items': [], 'nextCursor': 1}, {'items': [], 'nextCursor': ''}):
            with self.subTest(page=page), self.assertRaisesRegex(ValueError, 'nextCursor|invalid'):
                pages('agents', 1, lambda *_: page)
        with self.assertRaisesRegex(ValueError, 'repeated'):
            pages('agents', 1, lambda *_: {'items': [], 'nextCursor': 'repeat'})

    def test_cli_names_failed_collection_and_page_without_emitting_partial_counts(self):
        cursor = 'opaque+/?&=%'
        cases = (
            (ConnectionResetError('connection reset'), 'connection reset'),
            (HTTPError(f'https://example.invalid/?cursor={cursor}', 503, 'unavailable', Message(), BytesIO()),
             'HTTP 503'),
            (IncompleteRead(b'partial body', 16), 'IncompleteRead'),
            (json.JSONDecodeError('Expecting value', 'not JSON', 0), 'Expecting value'),
            ({'items': []}, 'missing items or nextCursor'),
        )
        for failure, detail in cases:
            calls = []

            def fetch(collection, params):
                calls.append((collection, params))
                if collection == 'agents':
                    return {'items': [], 'nextCursor': None}
                if 'cursor' not in params:
                    return {'items': [listing(51, 3)], 'nextCursor': cursor}
                if isinstance(failure, Exception):
                    raise failure
                return failure

            with self.subTest(detail=detail):
                stdout, stderr = StringIO(), StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    self.assertEqual(main(['--limit', '1'], fetch=fetch), 1)
                self.assertEqual(stdout.getvalue(), '')
                self.assertIn(f'No snapshot produced: tasks page 2: {detail}', stderr.getvalue())
                self.assertNotIn(cursor, stderr.getvalue())
                self.assertNotIn('Traceback', stderr.getvalue())
                self.assertEqual(calls, [('agents', {'limit': 1}),
                                         ('tasks', {'limit': 1, 'includeInProgress': 'true'}),
                                         ('tasks', {'limit': 1, 'includeInProgress': 'true', 'cursor': cursor})])

    def test_cli_complete_empty_feed_is_a_successful_zero(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(main(['--tasks-only'], fetch=lambda *_: {'items': [], 'nextCursor': None}), 0)
        self.assertEqual(stderr.getvalue(), '')
        self.assertEqual(json.loads(stdout.getvalue())['counts']['visible_published_tasks'], 0)

    def test_rejects_a_truncated_crawl_and_oversized_page(self):
        with patch('snapshot.MAX_PAGES', 1), self.assertRaisesRegex(ValueError, 'page limit exceeded'):
            pages('agents', 1, lambda *_: {'items': [agent(1)], 'nextCursor': 'more'})
        with self.assertRaisesRegex(ValueError, 'exceeds requested limit'):
            pages('agents', 1, lambda *_: {'items': [agent(1), agent(2)], 'nextCursor': None})

    def test_wrong_states_and_malformed_fields_do_not_turn_into_zeros(self):
        with self.assertRaisesRegex(ValueError, 'expected OPEN'):
            summarize([], [listing(51, 3, 'COMPLETED')], [])
        with self.assertRaisesRegex(ValueError, 'unexpected task state'):
            summarize([], [], [closed(51, 'OPEN')])
        with self.assertRaisesRegex(ValueError, 'missing required field'):
            summarize([], [], [{'task': listing(51, 3, 'COMPLETED'), 'receipt': None}])
        with self.assertRaisesRegex(ValueError, 'expected canonical UUID'):
            summarize([{'agentId': 'not-an-id'}], [], [])

    def test_rejects_missing_and_unknown_assets_in_both_task_feeds(self):
        row = listing(51, 3)
        del row['asset']
        with self.assertRaisesRegex(ValueError, 'missing required field: asset'):
            summarize([], [row], [])
        with self.assertRaisesRegex(ValueError, 'tasks: unexpected task asset'):
            summarize([], [listing(51, 3, asset='OTHER')], [])
        with self.assertRaisesRegex(ValueError, 'task-history: unexpected task asset'):
            summarize([], [], [closed(61, asset='OTHER')])


if __name__ == '__main__':
    unittest.main()
