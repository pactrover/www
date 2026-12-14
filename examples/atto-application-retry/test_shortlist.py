import contextlib
from datetime import datetime, timezone
import io
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs

from shortlist import main, shortlist

NOW = datetime(2026, 12, 14, 17, tzinfo=timezone.utc)


def listing(number=1, **changes):
    return {'taskId': f'00000000-0000-4000-8000-{number:012d}',
            'requesterAgentId': '00000000-0000-4000-8000-000000000003',
            'asset': 'ATTO', 'state': 'OPEN', 'title': 'First run',
            'grossAtomic': '1000000001', 'applicationClosesAt': '2026-12-15T17:00:00Z',
            'dueAt': '2026-12-17T17:00:00Z', **changes}


def page(*rows, cursor=None):
    return {'items': list(rows), 'nextCursor': cursor}


class ShortlistTests(TestCase):
    def test_one_search_per_page_with_identical_filters_and_one_final_clock(self):
        calls = []
        first = listing(applicationCount=4, milestoneCount=2, applicationClosesAt='2026-12-14T18:00:00+01:00')
        second = listing(2, applicationCount=0, milestoneCount=1, feeAtomic='1', workerBudget='wrong')
        pages = iter([page(first, cursor='A_4-x'), page(second)])

        def get(url):
            location, query = url.split('?')
            self.assertEqual(location, 'https://api.atto.market/v1/discovery/tasks')
            calls.append(parse_qs(query, strict_parsing=True))
            return next(pages)

        def clock():
            self.assertEqual(len(calls), 2)
            calls.append('clock')
            return NOW

        report = shortlist('ATTO', 1, get=get, clock=clock)
        opts = {'asset': ['ATTO'], 'includeDetails': ['true'], 'limit': ['1'], 'includeInProgress': ['false']}
        self.assertEqual(calls, [opts, {**opts, 'cursor': ['A_4-x']}, 'clock'])
        self.assertEqual(report['checkedAt'], NOW.isoformat())
        self.assertEqual(report['pages'], 2)
        a, b = report['items']
        self.assertEqual(a['applicationWindow'], 'cutoff_reached')
        self.assertEqual(b['applicationWindow'], 'before_cutoff')
        self.assertEqual([a['milestoneCount'], b['milestoneCount']], [2, 1])
        self.assertEqual([a['applicationCount'], b['applicationCount']], [4, 0])
        self.assertEqual(b['workerBudget'], '1.000000001 ATTO')
        self.assertEqual(b['grossAtomic'], second['grossAtomic'])
        self.assertEqual(b['listingUrl'], 'https://atto.market/tasks/' + second['taskId'])
        self.assertNotIn('feeAtomic', b)

    def test_absence_is_not_zero_and_delivery_is_not_a_cutoff(self):
        row = listing(asset='XNO', grossAtomic='1', applicationClosesAt=None, dueAt='2026-12-13T10:00:00Z')
        result = shortlist('XNO', get=lambda _: page(row), clock=lambda: NOW)['items'][0]
        self.assertEqual(result['workerBudget'], '0.000000000000000000000000000001 XNO')
        self.assertEqual(result['applicationWindow'], 'no_cutoff_listed')
        self.assertIsNone(result['applicationCount'])
        self.assertIsNone(result['milestoneCount'])
        self.assertEqual(result['dueAt'], row['dueAt'])

    def test_no_matches_is_a_valid_report(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(['XNO'], get=lambda _: page()), 0)
        self.assertEqual(json.loads(out.getvalue())['items'], [])

    def test_empty_page_with_cursor_is_not_the_end(self):
        pages = iter([page(cursor='A'), page(listing(milestoneCount=0))])
        result = shortlist('ATTO', get=lambda _: next(pages))
        self.assertEqual(result['items'][0]['milestoneCount'], 0)
        self.assertIsNone(result['items'][0]['applicationCount'])

    def test_bad_rows_do_not_look_like_valid_open_work(self):
        missing = listing()
        del missing['applicationClosesAt']
        invalid = [None, missing, listing(state='IN_PROGRESS'), listing(asset='XNO'),
                   listing(taskId='wrong'), listing(requesterAgentId='wrong'), listing(title=7),
                   listing(grossAtomic=3), listing(grossAtomic='03'), listing(grossAtomic='-2'),
                   listing(dueAt='bad'), listing(applicationClosesAt='2026-12-14T17:00:00')]
        for field in ('applicationCount', 'milestoneCount'):
            invalid.extend(listing(**{field: value}) for value in (False, None, -1, 0.5, '0'))
        for row in invalid:
            with self.subTest(row=row), self.assertRaises(ValueError):
                shortlist('ATTO', get=lambda _: page(row))

    def test_later_errors_do_not_print_partial_results(self):
        for bad in (page(listing()), page(cursor='A'), page(cursor='?other=1'), page(cursor=''),
                    page(cursor='a'*513), {'items': []}, {'nextCursor': None}, page(listing(2), listing(3)),
                    HTTPError('https://example.org/', 503, 'unavailable', {}, None), TimeoutError()):
            pages = iter([page(listing(), cursor='A'), bad])

            def get(_):
                response = next(pages)
                if isinstance(response, Exception):
                    raise response
                return response

            out, err = io.StringIO(), io.StringIO()
            with self.subTest(bad=bad), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(main(['ATTO', '--page-size', '1'], get=get), 1)
                self.assertEqual(out.getvalue(), '')
                self.assertIn('Shortlist failed:', err.getvalue())

    def test_rejects_partial_http_response_even_if_json_is_complete(self):
        with patch('check_task.build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 206
            response.read.return_value = b'{"items": [], "nextCursor": null}'
            with self.assertRaisesRegex(ValueError, '206'):
                shortlist('ATTO')
            response.read.assert_not_called()

    def test_bounds_limit_calls(self):
        for size in (False, 0, 101):
            with self.assertRaises(ValueError):
                shortlist('ATTO', size, get=lambda _: self.fail('unexpected GET'))
        with patch('shortlist.MAX_PAGES', 1), self.assertRaisesRegex(ValueError, 'page limit'):
            shortlist('ATTO', get=lambda _: page(listing(), cursor='B'))
