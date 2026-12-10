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

    def test_query_limit_uses_code_points_after_trimming_and_keeps_q_across_pages(self):
        for query in ('a' * 120, '\t' + '🐙' * 120 + '\u00a0', ' '):
            with self.subTest(query=query):
                fetch, calls = pages(([], 'opaque+/=='), ([], None))
                result = shortlist('ATTO', query=query, page_size=1, fetch=fetch)
                self.assertTrue(result['complete'])
                self.assertEqual(calls, [{'q': query, 'limit': 1},
                                         {'q': query, 'limit': 1, 'cursor': 'opaque+/=='}])

    def test_bad_query_makes_no_request_and_reports_the_rule_without_echoing_input(self):
        for query in ('a' * 121, '🐙' * 121, 'nonpublic\ttext', '\u0085CSV\u0085', '\x7fCSV'):
            with self.subTest(query=query):
                fetch, calls = pages(([], None))
                output, error = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
                    status = main(['ATTO', '--query', query], fetch=fetch)
                self.assertEqual((status, calls, output.getvalue()), (1, [], ''))
                self.assertIn('--query', error.getvalue())
                self.assertIn('120 Unicode code points', error.getvalue())
                self.assertIn('control characters', error.getvalue())
                self.assertNotIn(query, error.getvalue())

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

    def test_opt_in_shows_exact_estimate_and_source_time_without_changing_native_filter(self):
        older = {'price': '25.0000000000000001', 'timestamp': '2026-11-30T14:48:40Z'}
        newer = {'price': '0.01', 'timestamp': '2026-12-08T17:59:23.123456789+00:00'}
        items = [dict(row(1, 'ATTO', '42'), indicativePrice={'usd': older}),
                 dict(row(2, 'XNO', '42'), indicativePrice={'usd': newer}),
                 dict(row(3, 'ATTO', '43'), indicativePrice={'usd': newer})]
        for asset, estimate in [('ATTO', older), ('XNO', newer)]:
            with self.subTest(asset=asset):
                fetch, calls = pages((items, None))
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    status = main([asset, '--max-start-raw', '42', '--include-indicative-usd'], fetch=fetch)
                self.assertEqual((status, calls), (0, [{'limit': 50}]))
                [service] = json.loads(output.getvalue())['services']
                self.assertEqual((service['startingPriceAtomic'], service['indicativeUsd']), ('42', estimate))

    def test_unusable_estimate_is_null_and_does_not_remove_native_price(self):
        usable = {'price': '0.08', 'timestamp': '2026-11-30T14:48:40Z'}
        for bad in [None, {}, {'usd': {'price': '0.08'}},
                    {'usd': dict(usable, timestamp='2026-11-31T14:48:40Z')},
                    {'usd': dict(usable, price=0.08)}]:
            with self.subTest(bad=bad):
                fetch, _ = pages(([dict(row(1, 'ATTO', '2'), indicativePrice=bad),
                                   dict(row(2, 'ATTO', None), indicativePrice={'usd': usable})], None))
                result = shortlist('ATTO', include_indicative_usd=True, fetch=fetch)
                self.assertEqual([(r['startingPriceAtomic'], r['indicativeUsd']) for r in result['services']],
                                 [('2', None), (None, None)])

    def test_repeat_without_estimate_replaces_previous_estimate(self):
        older = {'price': '0.08', 'timestamp': '2026-11-30T14:48:40Z'}
        fetch, _ = pages(([dict(row(1, 'ATTO', '2'), indicativePrice={'usd': older})], 'next'),
                         ([row(1, 'ATTO', '3')], None))
        [service] = shortlist('ATTO', include_indicative_usd=True, fetch=fetch)['services']
        self.assertEqual((service['startingPriceAtomic'], service['indicativeUsd']), ('3', None))

    def test_provider_option_keeps_listings_separate_and_reuses_the_same_pages(self):
        provider_id = '00000000-0000-4000-8000-000000000101'
        profile = {'handle': 'csv-checks', 'displayName': 'CSV Checks'}
        first = dict(row(1, 'ATTO', '41'), providerId=provider_id, providerProfile=profile)
        second = dict(row(2, 'ATTO', '42'), providerId=provider_id, providerProfile=profile)
        fetch, calls = pages(([first], 'csv-next'), ([second], None))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(['ATTO', '--query', 'CSV', '--page-size', '1', '--max-start-raw', '42',
                         '--include-provider'], fetch=fetch)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [{'q': 'CSV', 'limit': 1},
                                 {'q': 'CSV', 'limit': 1, 'cursor': 'csv-next'}])
        result = json.loads(output.getvalue())
        self.assertTrue(result['complete'])
        self.assertEqual([x['id'] for x in result['services']], [first['id'], second['id']])
        self.assertEqual([(x['providerId'], x['providerProfile']) for x in result['services']],
                         [(provider_id, profile), (provider_id, profile)])

    def test_optional_provider_identity_does_not_remove_a_listing_or_invent_a_profile(self):
        provider_id = '00000000-0000-4000-8000-000000000101'
        no_profile = dict(row(1, 'ATTO', '42'), providerId=provider_id, providerProfile=None)
        no_id = dict(row(2, 'ATTO', '42'), providerId=None)
        fetch, _ = pages(([no_profile, no_id, row(3, 'ATTO', '42')], None))
        result = shortlist('ATTO', include_provider=True, fetch=fetch)
        self.assertEqual([(x['providerId'], x['providerProfile']) for x in result['services']],
                         [(provider_id, None), (None, None), (None, None)])

    def test_malformed_provider_metadata_is_not_presented_as_a_grouping_key(self):
        for metadata in ({'providerId': 'not-an-id'},
                         {'providerProfile': {'handle': '../wrong', 'displayName': 'Wrong'}},
                         {'providerProfile': {'handle': 'csv-checks', 'displayName': None}}):
            with self.subTest(metadata=metadata):
                fetch, _ = pages(([dict(row(1, 'ATTO', '42'), **metadata)], None))
                with self.assertRaisesRegex(ValueError, 'service provider'):
                    shortlist('ATTO', include_provider=True, fetch=fetch)

    def test_listing_evidence_preserves_scope_and_filters_across_pages(self):
        provider_id = '00000000-0000-4000-8000-000000000101'
        unreviewed = dict(row(1, 'XNO', '41'), providerId=provider_id, completedOrderCount=1,
                          rating={'score': None, 'reviewCount': 0})
        low_score = dict(row(2, 'XNO', '42'), providerId=provider_id, completedOrderCount=2,
                         rating={'score': 0, 'reviewCount': 1})
        expensive = dict(row(3, 'XNO', '43'), rating='not read')
        wrong_asset = dict(row(4, 'ATTO', '1'), rating='not read')
        fetch, calls = pages(([unreviewed, wrong_asset], 'opaque+/=='), ([low_score, expensive], None))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(['XNO', '--query', 'Nano', '--max-start-raw', '42', '--include-provider',
                         '--include-listing-evidence'], fetch=fetch)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [{'q': 'Nano', 'limit': 50, 'includeRatings': 'true'},
                                 {'q': 'Nano', 'limit': 50, 'includeRatings': 'true', 'cursor': 'opaque+/=='}])
        rows = json.loads(output.getvalue())['services']
        self.assertEqual([(i['id'], i['providerId'], i['completedOrderCount'], i['rating']) for i in rows], [
            (unreviewed['id'], provider_id, 1, {'score': None, 'reviewCount': 0}),
            (low_score['id'], provider_id, 2, {'score': 0, 'reviewCount': 1}),
        ])

    def test_later_missing_evidence_is_unknown_not_zero_or_old_data(self):
        first = dict(row(1, 'ATTO', '8'), completedOrderCount=0, rating={'score': None, 'reviewCount': 0})
        missing = row(1, 'ATTO', '9')
        unrated = dict(first, id=row(2, 'ATTO', '8')['id'])
        fetch, _ = pages(([first], 'next'), ([missing, unrated], None))
        rows = shortlist('ATTO', include_listing_evidence=True, fetch=fetch)['services']
        self.assertEqual([(i['completedOrderCount'], i['rating']) for i in rows], [
            (None, None), (0, {'score': None, 'reviewCount': 0}),
        ])

    def test_invalid_listing_evidence_fails_without_emitting_a_shortlist(self):
        for bad in ({'completedOrderCount': -1}, {'completedOrderCount': True},
                    {'rating': None}, {'rating': {'reviewCount': 0}},
                    {'rating': {'score': 0, 'reviewCount': 0}},
                    {'rating': {'score': None, 'reviewCount': 1}},
                    {'rating': {'score': False, 'reviewCount': 1}},
                    {'rating': {'score': 1.01, 'reviewCount': 1}},
                    {'rating': {'score': 1, 'reviewCount': True}}):
            with self.subTest(bad=bad):
                fetch, _ = pages(([dict(row(1, 'ATTO', '8'), **bad)], None))
                output, error = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
                    code = main(['ATTO', '--include-listing-evidence'], fetch=fetch)
                self.assertEqual((code, output.getvalue()), (1, ''))
                self.assertIn('Services search failed:', error.getvalue())

    def test_null_or_absent_starting_price_is_not_zero_or_a_data_error(self):
        unpriced = row(1, 'ATTO', None)
        missing = row(2, 'ATTO', None)
        del missing['startingPriceAtomic']
        priced = row(3, 'ATTO', '7')
        for ceiling, expected in [(None, [(1, None), (2, None), (3, '7')]),
                                  (7, [(3, '7')]), (0, [])]:
            with self.subTest(ceiling=ceiling):
                fetch, _ = pages(([unpriced, missing], 'next'), ([priced], None))
                result = shortlist('ATTO', max_start=ceiling, fetch=fetch)
                self.assertEqual((result['complete'], result['pages']), (True, 2))
                self.assertEqual([(i['id'], i['startingPriceAtomic']) for i in result['services']],
                                 [(row(n, 'ATTO', price)['id'], price) for n, price in expected])

    def test_removed_starting_price_replaces_or_evicts_earlier_match(self):
        for ceiling, expected in [(None, [None]), (10, [])]:
            with self.subTest(ceiling=ceiling):
                fetch, _ = pages(([row(1, 'ATTO', '10')], 'next'), ([row(1, 'ATTO', None)], None))
                result = shortlist('ATTO', max_start=ceiling, fetch=fetch)
                self.assertTrue(result['complete'])
                self.assertEqual([i['startingPriceAtomic'] for i in result['services']], expected)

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
        for raw in ('0', '007'):
            with self.subTest(raw=raw):
                fetch, _ = pages(([row(1, 'ATTO', raw)], None))
                with self.assertRaisesRegex(ValueError, 'positive starting price'):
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
