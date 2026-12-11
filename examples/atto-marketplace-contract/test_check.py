import json
from unittest import TestCase
from urllib.error import URLError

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
