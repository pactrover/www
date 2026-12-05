import contextlib
import io
import unittest
from email.message import Message
from urllib.error import HTTPError

import service_evidence as service


LISTING = '2bb1c46c-bcc3-4f66-8f8f-e3d6a1357150'


def detail(**fields):
    return {'id': LISTING, 'status': 'OPEN', **fields}


class ServiceEvidenceTests(unittest.TestCase):
    def test_completed_but_untimed_quote_and_listing_rating(self):
        def get(url):
            self.assertEqual(url, f'{service.API}/v1/services/{LISTING}?includeRatings=true&includeResponsiveness=true')
            return detail(completedOrderCount=1, rating={'score': 1, 'reviewCount': 1}, responsiveness={
                'serviceProvider': {'quote': {'averageSeconds': None, 'sampleCount': 0, 'completedCount': 1},
                                    'deliver': {'averageSeconds': 99, 'sampleCount': 1, 'completedCount': 2}}})

        result = service.inspect(LISTING, get=get)
        self.assertEqual(result['service']['completedOrderCount'], 1)
        self.assertEqual(result['service']['rating']['reviewCount'], 1)
        self.assertIsNone(result['providerTiming']['quote']['averageSeconds'])
        self.assertEqual(result['providerTiming']['quote']['completedCount'], 1)
        self.assertEqual(result['providerTiming']['deliver']['completedCount'], 2)
        self.assertEqual(result['publicReviewsUrl'], f'{service.API}/v1/discovery/reviews/SERVICE/{LISTING}?limit=5')

    def test_missing_fields_are_not_zero(self):
        result = service.inspect(LISTING, get=lambda _: detail(status='CLOSED'))
        self.assertEqual(result['service']['status'], 'CLOSED')
        self.assertIsNone(result['service']['completedOrderCount'])
        self.assertIsNone(result['service']['rating'])
        self.assertIsNone(result['providerTiming'])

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
                service.timing({'averageSeconds': average, 'sampleCount': samples, 'completedCount': completed})

    def test_http_failure_is_not_an_empty_report(self):
        def missing(url):
            raise HTTPError(url, 404, 'Not Found', Message(), None)

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(service.main([LISTING], get=missing), 1)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('HTTP 404', err.getvalue())


if __name__ == '__main__':
    unittest.main()
