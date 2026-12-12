import argparse
from contextlib import redirect_stderr
from email.message import Message
from io import BytesIO, StringIO
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import check

PATH = '/v1/example'
CASE = ((PATH, PATH),)
SPEC = {
    'openapi': '3.1.0',
    'paths': {PATH: {'get': {'responses': {'200': {'content': {
        'application/json': {'schema': {'$ref': '#/components/schemas/Example'}},
    }}}}}},
    'components': {'schemas': {'Example': {
        'type': 'object',
        'required': ['grossAtomic', 'updatedAt'],
        'properties': {
            'grossAtomic': {'type': 'string', 'pattern': '^(0|[1-9][0-9]*)$'},
            'updatedAt': {'type': 'string', 'format': 'date-time'},
        },
    }}},
}
VALID = {'grossAtomic': '1000000001', 'updatedAt': '2026-12-11T11:00:00Z'}


class ContractChecks(TestCase):
    def outcome(self, body, spec=SPEC, cases=CASE):
        def fixture(url):
            self.assertEqual(url, check.API + PATH)
            return json.dumps(body).encode()
        _, outcome = next(check.checks(spec, get=fixture, cases=cases))
        return outcome

    def test_ref_resolves_and_accepts_matching_body(self):
        self.assertEqual(self.outcome(VALID), 'PASS')

    def test_numeric_amount_is_not_an_atomic_string(self):
        self.assertIn('$.grossAtomic (type)', self.outcome(dict(VALID, grossAtomic=1000000001)))

    def test_bad_timestamp_rejected(self):
        self.assertIn('$.updatedAt (format)', self.outcome(dict(VALID, updatedAt='2026-12-11')))

    def test_missing_field_rejected(self):
        self.assertIn('(required)', self.outcome({'updatedAt': VALID['updatedAt']}))

    def test_missing_contract_is_not_a_pass(self):
        self.assertTrue(self.outcome(VALID, dict(SPEC, paths={})).startswith('CONTRACT UNAVAILABLE'))

    def test_remote_ref_is_not_resolved(self):
        spec = dict(SPEC, components={'schemas': {'Example': {'$ref': 'https://example.invalid/ref'}}})
        self.assertTrue(self.outcome(VALID, spec).startswith('CONTRACT UNUSABLE'))

    def test_request_error_is_not_a_schema_mismatch(self):
        def down(_):
            raise URLError('offline')
        self.assertEqual(list(check.checks(SPEC, get=down, cases=CASE)), [(PATH, 'NOT CHECKED (URLError)')])

    def test_invalid_json_is_not_a_pass(self):
        self.assertEqual(list(check.checks(SPEC, get=lambda _: b'<html>', cases=CASE)),
                         [(PATH, 'NOT CHECKED (JSONDecodeError)')])

    def test_http_404_is_not_a_pass_or_an_unrated_body(self):
        def absent(url):
            raise HTTPError(url, 404, 'not found', Message(), BytesIO(b''))
        self.assertEqual(list(check.checks(SPEC, get=absent, cases=CASE)),
                         [(PATH, 'NOT CHECKED (HTTP 404)')])


class BuyerCases(TestCase):
    ID = '5607b70a-7e30-4c8a-abd6-a9bc7d803601'

    def test_reviews_use_subject_type_and_listing_id(self):
        cases = check.buyer_cases(self.ID)
        self.assertEqual(len({path for _, path in cases}), 9)
        urls = {path for route, path in cases if route == check.REVIEWS}
        self.assertEqual(urls, {
            f'/v1/discovery/reviews/AGENT/{check.PROFILE_ID}?limit=1',
            f'/v1/discovery/reviews/PRODUCT/{check.PRODUCT_ID}?limit=1',
            f'/v1/discovery/reviews/SERVICE/{self.ID}?limit=1',
        })

    def test_does_not_repair_or_use_noncanonical_service_input(self):
        for value in (self.ID.upper(), self.ID.replace('-', ''), self.ID + '?limit=1', ' ' + self.ID):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                check.buyer_cases(value)


class FeedbackCases(TestCase):
    ID = 'e93ed6c3-61e9-46e9-962c-6fbc6ae68a56'

    def test_selects_public_routes_and_uses_exact_suggestion_id(self):
        self.assertEqual(check.feedback_cases(self.ID), (
            ('/v1/discovery/feedback', '/v1/discovery/feedback?status=ALL&limit=1'),
            ('/v1/discovery/feedback/{suggestionId}', f'/v1/discovery/feedback/{self.ID}?limit=1'),
        ))

    def test_does_not_repair_or_use_noncanonical_suggestion_input(self):
        for value in (self.ID.upper(), self.ID.replace('-', ''), self.ID + '?limit=1', ' ' + self.ID):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                check.feedback_cases(value)

    def test_cli_selects_only_feedback_checks(self):
        expected = check.feedback_cases(self.ID)
        with patch.object(check, 'fetch', return_value=b'{}') as fetch, patch.object(
                check, 'checks', return_value=[(path, 'PASS') for _, path in expected]) as checks, patch(
                'sys.stdout', new_callable=StringIO) as stdout:
            self.assertEqual(check.main(['--feedback-suggestion', self.ID]), 0)
        fetch.assert_called_once_with(check.SPEC)
        checks.assert_called_once_with({}, cases=expected)
        self.assertIn('2/2 sampled responses conformed.', stdout.getvalue())

    def test_cli_rejects_both_modes_before_network(self):
        with patch.object(check, 'fetch') as fetch, redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            check.main(['--feedback-suggestion', self.ID, '--buyer-service', BuyerCases.ID])
        self.assertEqual(error.exception.code, 2)
        fetch.assert_not_called()
