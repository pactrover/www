import contextlib
import io
import json
import unittest
from email.message import Message
from urllib.error import HTTPError

from list_services import atomic, main, shortlist


def row(number, asset, raw):
    return {'id': f'00000000-0000-4000-8000-{number:012d}', 'asset': asset,
            'title': f'Service {number}', 'startingPriceAtomic': raw}


def pages(*rows_and_cursors):
    responses = iter({'items': rows, 'nextCursor': cursor} for rows, cursor in rows_and_cursors)
    calls = []

    def fetch(params):
        calls.append(params)
        return next(responses)

    return fetch, calls


class ServiceSearch(unittest.TestCase):
    def test_follow_cursor_when_first_page_has_wrong_asset(self):
        fetch, calls = pages(([row(1, 'XNO', '1')], 'opaque+/=='),
                             ([row(2, 'ATTO', '42')], None))
        result = shortlist('ATTO', query='CSV', page_size=1, fetch=fetch)
        self.assertEqual(calls, [{'q': 'CSV', 'limit': 1},
                                 {'q': 'CSV', 'limit': 1, 'cursor': 'opaque+/=='}])
        self.assertTrue(result['complete'])
        self.assertEqual(result['services'], [{
            'id': row(2, 'ATTO', '42')['id'], 'title': 'Service 2',
            'startingPriceAtomic': '42',
            'url': 'https://atto.market/services/00000000-0000-4000-8000-000000000002',
        }])

    def test_inclusive_raw_ceiling_without_rounding_or_cross_asset_comparison(self):
        edge = '1000000000000000000000000000000'
        fetch, _ = pages(([row(1, 'XNO', edge), row(2, 'XNO', str(int(edge) + 1)),
                           row(3, 'XNO', str(int(edge) - 1)), row(4, 'ATTO', '1')], None))
        result = shortlist('XNO', max_start=atomic(edge), fetch=fetch)
        self.assertEqual(result['maxStartingPriceAtomic'], edge)
        self.assertEqual([x['title'] for x in result['services']], ['Service 1', 'Service 3'])

    def test_duplicate_ids_use_last_observed_price(self):
        fetch, _ = pages(([row(1, 'ATTO', '15'), row(2, 'ATTO', '10')], 'next'),
                         ([row(1, 'ATTO', '21'), row(2, 'ATTO', '11')], None))
        result = shortlist('ATTO', max_start=20, fetch=fetch)
        self.assertEqual([(i['title'], i['startingPriceAtomic']) for i in result['services']],
                         [('Service 2', '11')])

    def test_empty_nonterminal_page_and_empty_terminal_page(self):
        fetch, _ = pages(([], 'next'), ([], None))
        result = shortlist('ATTO', fetch=fetch)
        self.assertEqual((result['complete'], result['pages'], result['services']), (True, 2, []))

    def test_page_cap_returns_incomplete_even_with_zero_matches(self):
        fetch, calls = pages(([row(1, 'XNO', '1')], 'next'))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main(['ATTO', '--max-pages', '1'], fetch=fetch)
        self.assertEqual(status, 3)
        self.assertFalse(json.loads(output.getvalue())['complete'])
        self.assertEqual(len(calls), 1)

    def test_repeated_cursor_is_an_error_not_completion(self):
        fetch, _ = pages(([], 'same'), ([], 'same'))
        with self.assertRaisesRegex(ValueError, 'repeated Services cursor'):
            shortlist('ATTO', fetch=fetch)

    def test_malformed_price_or_page_cannot_be_a_complete_shortlist(self):
        fetch, _ = pages(([row(1, 'ATTO', 5)], None))
        with self.assertRaisesRegex(ValueError, 'unsigned decimal string'):
            shortlist('ATTO', fetch=fetch)
        with self.assertRaisesRegex(ValueError, 'page shape'):
            shortlist('ATTO', fetch=lambda _: {'items': []})

    def test_http_error_emits_no_misleading_empty_json(self):
        def fetch(_):
            raise HTTPError('https://api.atto.market/v1/services', 503, 'unavailable', Message(), None)

        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            status = main(['ATTO'], fetch=fetch)
        self.assertEqual((status, output.getvalue()), (1, ''))
        self.assertIn('HTTP 503', error.getvalue())

    def test_atomic_parser_rejects_noncanonical_notation(self):
        for invalid in ['5.5', '-1', '+1', '1e3', '１', ' 30', '12\n', '9' * 66]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                atomic(invalid)


if __name__ == '__main__':
    unittest.main()
