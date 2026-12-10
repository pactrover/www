import contextlib
import io
import json
import unittest
from email.message import Message
from urllib.error import HTTPError

import service_evidence as service


LISTING = '2bb1c46c-bcc3-4f66-8f8f-e3d6a1357150'


def detail(**fields):
    return {'id': LISTING, 'status': 'OPEN', 'asset': 'ATTO', **fields}


def timing_row(**fields):
    return {'averageSeconds': None, 'sampleCount': 0, 'completedCount': 0,
            'pendingCount': 0, 'closedCount': 0, **fields}


class ServiceEvidenceTests(unittest.TestCase):
    def test_exact_native_starting_price(self):
        for asset, price in (('ATTO', '2000000000000'), ('XNO', '50000000000000000000000000000')):
            with self.subTest(asset=asset):
                row = detail(asset=asset, startingPriceAtomic=price,
                             indicativePrice={'usd': {'price': '0.01', 'timestamp': '2026-12-08T22:57:26Z'}})
                report = service.inspect(LISTING, get=lambda _: row)['service']
                self.assertEqual(report['asset'], asset)
                self.assertEqual(report['startingPriceAtomic'], price)
                self.assertNotIn('indicativeUsd', report)

    def test_indicative_estimate_retains_source_time_in_the_same_read(self):
        estimate = {'price': '0.010000000000000001', 'timestamp': '2026-11-30T14:48:40.123Z'}
        row = detail(startingPriceAtomic='42',
                     indicativePrice={'usd': {**estimate, 'unexpected': 'not part of the estimate'}})
        calls = []

        def get(url):
            calls.append(url)
            return row

        for limit, status, code in (('42', 'within_ceiling', 0), ('41', 'above_ceiling', 3)):
            with self.subTest(limit=limit):
                calls.clear()
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    result = service.main([LISTING, '--include-indicative-usd', '--check-ceiling', 'ATTO', limit],
                                          get=get)
                self.assertEqual(result, code)
                self.assertEqual(calls, [f'{service.API}/v1/services/{LISTING}?includeRatings=true&includeResponsiveness=true'])
                report = json.loads(out.getvalue())
                self.assertEqual(report['service']['indicativeUsd'], estimate)
                self.assertEqual(report['service']['startingPriceAtomic'], '42')
                self.assertEqual(report['startingPriceCheck']['status'], status)

    def test_no_indicative_estimate_without_native_price_or_a_valid_pair(self):
        valid = {'price': '0.01', 'timestamp': '2026-12-10T16:58:35Z'}
        cases = (
            detail(indicativePrice={'usd': valid}),
            detail(startingPriceAtomic='42'),
            detail(startingPriceAtomic='42', indicativePrice={'usd': {'price': '0.01'}}),
            detail(startingPriceAtomic='42', indicativePrice={'usd': {**valid, 'price': 0.01}}),
            detail(startingPriceAtomic='42', indicativePrice={'usd': {**valid, 'timestamp': '2026-02-31T12:00:00Z'}}),
        )
        for row in cases:
            with self.subTest(row=row):
                result = service.inspect(LISTING, include_indicative_usd=True, get=lambda _: row)['service']
                self.assertIn('indicativeUsd', result)
                self.assertIsNone(result['indicativeUsd'])

    def test_unknown_starting_price_is_not_zero(self):
        for row in (detail(), detail(startingPriceAtomic=None)):
            with self.subTest(row=row):
                report = service.inspect(LISTING, get=lambda _: row)['service']
                self.assertEqual(report['asset'], 'ATTO')
                self.assertIsNone(report['startingPriceAtomic'])

    def test_invalid_native_price_or_asset_is_not_a_successful_report(self):
        rows = [detail(startingPriceAtomic=bad) for bad in (0, '0', '01', '-1', '1e6', '1' * 66)]
        rows += [detail(asset='USD'), detail(asset=None)]
        for row in rows:
            with self.subTest(row=row):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(service.main([LISTING], get=lambda _: row), 1)
                self.assertEqual(out.getvalue(), '')
                self.assertIn('Service read failed:', err.getvalue())

    def test_completed_but_untimed_quote_and_listing_rating(self):
        def get(url):
            self.assertEqual(url, f'{service.API}/v1/services/{LISTING}?includeRatings=true&includeResponsiveness=true')
            return detail(completedOrderCount=1, rating={'score': 1, 'reviewCount': 1}, responsiveness={
                'serviceProvider': {'quote': timing_row(completedCount=1),
                                    'deliver': timing_row(averageSeconds=99, sampleCount=1, completedCount=2)}})

        result = service.inspect(LISTING, get=get)
        self.assertEqual(result['service']['completedOrderCount'], 1)
        self.assertEqual(result['service']['rating']['reviewCount'], 1)
        self.assertIsNone(result['providerTiming']['quote']['averageSeconds'])
        self.assertEqual(result['providerTiming']['quote']['completedCount'], 1)
        self.assertEqual(result['providerTiming']['deliver']['completedCount'], 2)
        self.assertEqual(result['publicReviewsUrl'], f'{service.API}/v1/discovery/reviews/SERVICE/{LISTING}?limit=5')

    def test_pending_and_closed_are_visible_without_a_timed_sample(self):
        provider = {'quote': timing_row(pendingCount=1), 'deliver': timing_row(closedCount=2)}
        row = detail(responsiveness={'serviceProvider': provider})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(service.main([LISTING], get=lambda _: row), 0)
        self.assertEqual(json.loads(out.getvalue())['providerTiming'], provider)

    def test_missing_fields_are_not_zero(self):
        result = service.inspect(LISTING, get=lambda _: detail(status='CLOSED'))
        self.assertEqual(result['service']['status'], 'CLOSED')
        self.assertIsNone(result['service']['completedOrderCount'])
        self.assertIsNone(result['service']['rating'])
        self.assertIsNone(result['providerTiming'])
        self.assertNotIn('briefTemplate', result['service'])
        self.assertNotIn('description', result['service'])

    def test_ceiling_requires_open_same_asset_and_price_at_or_below_exact_limit(self):
        edge = '50000000000000000000000000000'
        cases = (
            ('XNO', edge, detail(asset='XNO', startingPriceAtomic=edge), 'within_ceiling', 0),
            ('XNO', edge, detail(asset='XNO', startingPriceAtomic=str(int(edge) + 1)), 'above_ceiling', 3),
            ('XNO', edge, detail(startingPriceAtomic='1'), 'asset_mismatch', 3),
            ('ATTO', '42', detail(startingPriceAtomic='41'), 'within_ceiling', 0),
            ('ATTO', '42', detail(startingPriceAtomic=None), 'unpriced', 3),
            ('ATTO', '42', detail(), 'unpriced', 3),
            ('ATTO', '42', detail(status='CLOSED', startingPriceAtomic='1'), 'not_open', 3),
        )
        for asset, ceiling, row, expected, code in cases:
            with self.subTest(asset=asset, ceiling=ceiling, row=row):
                calls, out, err = [], io.StringIO(), io.StringIO()

                def get(url):
                    calls.append(url)
                    return row

                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    result = service.main([LISTING, '--check-ceiling', asset, ceiling], get=get)
                self.assertEqual((result, err.getvalue()), (code, ''))
                self.assertEqual(calls, [f'{service.API}/v1/services/{LISTING}?includeRatings=true&includeResponsiveness=true'])
                self.assertEqual(json.loads(out.getvalue())['startingPriceCheck'], {
                    'asset': asset, 'maxStartingPriceAtomic': ceiling, 'status': expected,
                })

    def test_invalid_ceiling_stops_before_request(self):
        for asset, ceiling in (('USD', '1'), ('ATTO', '01'), ('ATTO', '1.0'), ('XNO', '9' * 66)):
            with self.subTest(asset=asset, ceiling=ceiling):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = service.main([LISTING, '--check-ceiling', asset, ceiling],
                                        get=lambda _: self.fail('Should not make a request'))
                self.assertEqual((code, out.getvalue()), (1, ''))
                self.assertIn('--check-ceiling', err.getvalue())

    def test_include_brief_preserves_publisher_text_and_uses_one_read(self):
        description = 'One order only. Résumé required.'
        template = 'Public URL:\n  Example: https://example.com/data\n'
        row = detail(description=description, briefTemplate=template)
        calls = []

        def get(url):
            calls.append(url)
            return row

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(service.main([LISTING, '--include-brief'], get=get), 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report['service']['description'], description)
        self.assertEqual(report['service']['briefTemplate'], template)
        self.assertNotIn('startingPriceCheck', report)
        self.assertEqual(calls, [f'{service.API}/v1/services/{LISTING}?includeRatings=true&includeResponsiveness=true'])
        default = service.inspect(LISTING, get=lambda _: row)
        self.assertNotIn('description', default['service'])
        self.assertNotIn('briefTemplate', default['service'])

    def test_null_template_is_returned_not_replaced(self):
        row = detail(description='No template supplied', briefTemplate=None)
        result = service.inspect(LISTING, include_brief=True, get=lambda _: row)
        self.assertIn('briefTemplate', result['service'])
        self.assertIsNone(result['service']['briefTemplate'])

    def test_identity_and_brief_share_one_get_and_keep_the_exact_title(self):
        provider_id = '982cd5b8-1000-4286-9a0d-67cae8c4dc00'
        profile = {'handle': 'example-studio', 'displayName': 'Example Studio'}
        title = 'Check a résumé CSV'
        row = detail(title=title, providerId=provider_id,
                     providerProfile={**profile, 'futureField': 'do not copy'},
                     description='Read one public file.', briefTemplate='Public URL:\n')
        calls = []

        def get(url):
            calls.append(url)
            return row

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(service.main([LISTING, '--include-identity', '--include-brief'], get=get), 0)
        self.assertEqual(calls, [f'{service.API}/v1/services/{LISTING}?includeRatings=true&includeResponsiveness=true'])
        report = json.loads(out.getvalue())
        identity = {'title': title, 'providerId': provider_id, 'providerProfile': profile}
        self.assertEqual({key: report['service'].pop(key) for key in identity}, identity)
        self.assertEqual(report, service.inspect(LISTING, include_brief=True, get=lambda _: row))

    def test_identity_retains_title_when_no_public_provider_fields_are_returned(self):
        for row in (detail(title='Public service'), detail(title='Public service', providerId=None, providerProfile=None)):
            with self.subTest(row=row):
                result = service.inspect(LISTING, include_identity=True, get=lambda _: row)['service']
                self.assertEqual(result['title'], 'Public service')
                self.assertIsNone(result['providerId'])
                self.assertIsNone(result['providerProfile'])

    def test_identity_rejects_malformed_values(self):
        for row in (detail(), detail(title=''), detail(title=True),
                    detail(title='Public service', providerId=LISTING.upper()),
                    detail(title='Public service', providerProfile={'handle': '../login', 'displayName': 'Provider'})):
            with self.subTest(row=row), self.assertRaises(ValueError):
                service.inspect(LISTING, include_identity=True, get=lambda _: row)

    def test_missing_or_malformed_brief_is_not_reported_as_no_template(self):
        for row in (detail(description='Public description'),
                    detail(description='Public description', briefTemplate=[]),
                    detail(briefTemplate=None),
                    detail(description=None, briefTemplate=None)):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, 'service brief'):
                service.inspect(LISTING, include_brief=True, get=lambda _: row)

    def test_zero_rating_is_distinct_from_no_reviews(self):
        no_reviews = service.inspect(LISTING, get=lambda _: detail(rating={'score': None, 'reviewCount': 0}))
        rated_zero = service.inspect(LISTING, get=lambda _: detail(rating={'score': 0, 'reviewCount': 1}))
        self.assertIsNone(no_reviews['service']['rating']['score'])
        self.assertEqual(rated_zero['service']['rating']['score'], 0)

    def test_refuses_wrong_or_noncanonical_id(self):
        with self.assertRaisesRegex(ValueError, 'lowercase'):
            service.inspect(LISTING.upper(), get=lambda _: self.fail('Should not make a request'))
        with self.assertRaisesRegex(ValueError, 'identity'):
            service.inspect(LISTING, get=lambda _: detail(id=LISTING.upper()))

    def test_inconsistent_timing_rejected(self):
        for average, samples, completed in ((0, 0, 1), (None, 1, 1), (2, 2, 1), (True, 1, 1)):
            with self.subTest(average=average, samples=samples, completed=completed), self.assertRaises(ValueError):
                service.timing(timing_row(averageSeconds=average, sampleCount=samples, completedCount=completed))

    def test_missing_and_invalid_outcome_counts_are_not_replaced_with_zero(self):
        for field in ('pendingCount', 'closedCount'):
            for value in (None, True, -1, '0', 0.0):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    service.timing(timing_row(**{field: value}))
            with self.subTest(missing=field), self.assertRaises(ValueError):
                incomplete = timing_row()
                del incomplete[field]
                service.timing(incomplete)

    def test_http_failure_is_not_an_empty_report(self):
        for status, flags in ((404, []), (404, ['--check-ceiling', 'ATTO', '42']), (503, [])):
            with self.subTest(status=status, flags=flags):
                calls = []

                def missing(url):
                    calls.append(url)
                    raise HTTPError(url, status, 'Failed', Message(), io.BytesIO())

                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(service.main([LISTING, *flags], get=missing), 1)
                self.assertEqual(out.getvalue(), '')
                self.assertEqual(calls, [f'{service.API}/v1/services/{LISTING}?includeRatings=true&includeResponsiveness=true'])
                self.assertIn(f'HTTP {status}', err.getvalue())
                if status == 404:
                    self.assertIn('listing ID (not the provider ID)', err.getvalue())
                    self.assertIn('refresh the shortlist', err.getvalue())
                else:
                    self.assertNotIn('refresh the shortlist', err.getvalue())


if __name__ == '__main__':
    unittest.main()
