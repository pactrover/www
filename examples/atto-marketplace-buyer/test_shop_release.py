import contextlib
from email.message import Message
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

import shop_release as shop

PRODUCT = 'd00039fa-e928-46be-a06e-aa271118415d'
RELEASE = '1cfdbbcc-c8b2-4c2f-94da-77f1fdf577b2'
OTHER = '366d7b2e-9bd0-43e9-96a0-8a01d9334117'
URL = f'https://api.atto.market/v1/products/{PRODUCT}?includeDetails=true'
ROW = {
    'productId': PRODUCT, 'sellerAgentId': OTHER, 'releaseId': RELEASE,
    'releaseSequence': 2, 'releaseHash': 'a' * 64, 'manifestHash': 'b' * 64,
    'asset': 'ATTO', 'priceAtomic': '10000000000000',
}
INVENTORY = {'available': 9, 'sold': 1, 'reserved': 0, 'allTimeSold': 1}
USD = {'price': '0.38010974411248876', 'timestamp': '2026-11-30T14:48:40Z'}
FILE_ID = '8105f48c-6c0f-4975-8d16-0377d43b3ded'
FILE = {'fileId': FILE_ID, 'filename': 'guide 🛒.md',
        'byteLength': 41407, 'mediaType': 'application/octet-stream'}


class ShopReleaseTest(unittest.TestCase):
    def run_cli(self, get, *args):
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = shop.main([PRODUCT, *args], get=get)
        return code, output.getvalue(), error.getvalue()

    def test_one_public_product_detail_read(self):
        calls = []

        def get(url):
            calls.append(url)
            return {**ROW, 'inventory': INVENTORY, 'indicativePrice': {'usd': USD},
                    'summaryMarkdown': 'Not part of the report'}

        result = shop.inspect(PRODUCT, get=get)
        self.assertEqual(calls, [URL])
        self.assertEqual(result['inventory'], INVENTORY)
        self.assertEqual(result['indicativeUsd'], USD)
        self.assertEqual(result['comparison'], 'not_requested')
        self.assertNotIn('summaryMarkdown', result)
        self.assertTrue(result['observedAt'].endswith('+00:00'))

    def test_missing_or_unusable_estimate_is_not_zero_or_a_read_error(self):
        self.assertIsNone(shop.inspect(PRODUCT, get=lambda _: ROW)['indicativeUsd'])
        for value in (None, {}, {'usd': []}, {'usd': {'price': '0'}},
                      {'usd': {**USD, 'price': 0}}, {'usd': {**USD, 'price': '-1'}},
                      {'usd': {**USD, 'timestamp': '2026-02-31T12:00:00Z'}},
                      {'usd': {**USD, 'timestamp': '2026-11-30T14:48:40'}}):
            with self.subTest(value=value):
                result = shop.inspect(PRODUCT, get=lambda _: {**ROW, 'indicativePrice': value})
                self.assertIsNone(result['indicativeUsd'])
                self.assertEqual(result['priceAtomic'], ROW['priceAtomic'])
        zero = {'price': '0', 'timestamp': '2026-11-30T14:48:40.123+00:00'}
        result = shop.inspect(PRODUCT, get=lambda _: {**ROW, 'indicativePrice': {'usd': zero}})
        self.assertEqual(result['indicativeUsd'], zero)

    def test_estimate_changes_do_not_change_reviewed_native_terms(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            first = {**ROW, 'indicativePrice': {'usd': USD}}
            code, out, err = self.run_cli(lambda _: first, '--save', str(path))
            self.assertEqual((code, out, err), (0, '', ''))
            before = path.read_bytes()
            self.assertEqual(json.loads(before)['indicativeUsd'], USD)
            newer = {'price': '0.381', 'timestamp': '2026-12-01T10:00:00Z'}
            live = {**ROW, 'indicativePrice': {'usd': newer}}
            code, out, err = self.run_cli(lambda _: live, '--against', str(path))
            report = json.loads(out)
            self.assertEqual((code, err, report['comparison'], report['changedFields']), (0, '', 'match', []))
            self.assertEqual(report['indicativeUsd'], newer)
            code, out, err = self.run_cli(lambda _: {**first, 'priceAtomic': '20000000000000'},
                                          '--against', str(path))
            self.assertEqual((code, err), (3, ''))
            self.assertEqual(json.loads(out)['changedFields'], ['priceAtomic'])
            self.assertEqual(path.read_bytes(), before)

    def test_opt_in_saves_public_review_details_from_the_same_read_only(self):
        calls = []
        license_text = 'Quote with attribution.\nDo not redistribute the complete bundle.  '

        def get(url):
            calls.append(url)
            return {**ROW, 'licenseText': license_text, 'summaryMarkdown': 'not saved',
                    'files': [{**FILE, 'downloadUrl': 'not saved'}]}

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            code, out, err = self.run_cli(get, '--save', str(path), '--include-review-details')
            self.assertEqual((code, out, err), (0, '', ''))
            saved = json.loads(path.read_bytes())
            self.assertEqual(saved['releaseId'], RELEASE)
            self.assertEqual(saved['reviewDetails'], {'licenseText': license_text, 'files': [FILE]})
            self.assertNotIn('summaryMarkdown', saved)
            self.assertEqual(calls, [URL])
        self.assertNotIn('reviewDetails', shop.inspect(PRODUCT, get=get))

    def test_opt_in_recheck_reports_current_details_and_accepts_an_old_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'old.json'
            before = json.dumps(ROW).encode('utf-8')
            path.write_bytes(before)
            live = {**ROW, 'licenseText': 'New public license.', 'files': [FILE],
                    'releaseId': OTHER, 'releaseSequence': 3, 'releaseHash': 'c' * 64}
            code, out, err = self.run_cli(lambda _: live, '--against', str(path),
                                          '--include-review-details')
            self.assertEqual((code, err), (3, ''))
            report = json.loads(out)
            self.assertEqual(report['comparison'], 'changed')
            self.assertEqual(report['changedFields'], ['releaseId', 'releaseSequence', 'releaseHash'])
            self.assertEqual(report['reviewDetails'], {'licenseText': live['licenseText'], 'files': [FILE]})
            self.assertEqual(path.read_bytes(), before)

    def test_review_details_absence_or_malformed_metadata_fails_only_on_opt_in(self):
        cases = ({}, {'licenseText': None, 'files': []}, {'licenseText': 'ok', 'files': None},
                 {'licenseText': 'ok', 'files': [None]},
                 *({'licenseText': 'ok', 'files': [{**FILE, key: bad}]}
                   for key, bad in (('fileId', FILE_ID.upper()), ('filename', None),
                                    ('byteLength', True), ('byteLength', -1), ('mediaType', 2))))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            for fields in cases:
                with self.subTest(fields=fields):
                    get = lambda _: {**ROW, **fields}
                    code, out, err = self.run_cli(get, '--save', str(path), '--include-review-details')
                    self.assertEqual((code, out), (1, ''))
                    self.assertIn('Shop check failed:', err)
                    self.assertFalse(path.exists())
                    code, out, err = self.run_cli(get)
                    self.assertEqual((code, err), (0, ''))
                    self.assertNotIn('reviewDetails', json.loads(out))

    def test_empty_public_file_list_and_zero_byte_file_are_not_missing_metadata(self):
        for files in ([], [{**FILE, 'byteLength': 0}]):
            with self.subTest(files=files):
                live = {**ROW, 'licenseText': 'Public terms.', 'files': files}
                report = shop.inspect(PRODUCT, include_review_details=True, get=lambda _: live)
                self.assertEqual(report['reviewDetails'], {'licenseText': 'Public terms.', 'files': files})

    def test_strict_metadata_comparison_is_separate_from_release_terms(self):
        license_text = 'Quote with attribution.\nKeep this exact text.  '
        second = {**FILE, 'fileId': OTHER, 'filename': 'data.csv'}
        baseline = {**ROW, 'reviewDetails': {'licenseText': license_text, 'files': [FILE, second]}}
        cases = (
            ({**ROW, 'licenseText': license_text, 'files': [second, FILE]}, [], 'match'),
            ({**ROW, 'licenseText': license_text.rstrip(), 'files': [FILE, second]}, ['licenseText'], 'match'),
            ({**ROW, 'licenseText': license_text, 'files': [FILE]}, ['files'], 'match'),
            ({**ROW, 'licenseText': license_text, 'files': [FILE, {**second, 'byteLength': 1}]}, ['files'], 'match'),
            ({**ROW, 'licenseText': 'Revised', 'files': [], 'releaseId': OTHER}, ['licenseText', 'files'], 'changed'),
            ({**ROW, 'licenseText': license_text, 'files': [FILE, second], 'releaseId': OTHER}, [], 'changed'),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            before = json.dumps(baseline).encode('utf-8')
            path.write_bytes(before)
            for live, details_changed, terms_status in cases:
                with self.subTest(details_changed=details_changed, terms_status=terms_status):
                    calls = []

                    def get(url):
                        calls.append(url)
                        return {**live, 'inventory': INVENTORY}

                    code, out, err = self.run_cli(get, '--against', str(path),
                                                  '--compare-review-details', '--require-available')
                    self.assertEqual((code, err), (3 if details_changed or terms_status == 'changed' else 0, ''))
                    report = json.loads(out)
                    self.assertEqual(report['comparison'], terms_status)
                    self.assertEqual(report['availabilityCheck'], 'available')
                    self.assertEqual(report['reviewDetailsComparison'], {
                        'status': 'changed' if details_changed else 'match', 'changedFields': details_changed,
                    })
                    self.assertEqual(report['reviewDetails'], {'licenseText': live['licenseText'], 'files': live['files']})
                    self.assertEqual(calls, [URL])
                    self.assertEqual(path.read_bytes(), before)

    def test_strict_metadata_comparison_rejects_missing_or_ambiguous_evidence(self):
        valid = {'licenseText': 'Public license', 'files': [FILE]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            for review in ({}, {'reviewDetails': None}, {'reviewDetails': {'licenseText': 'ok'}},
                           {'reviewDetails': {**valid, 'files': [FILE, FILE]}}):
                with self.subTest(baseline=review):
                    path.write_text(json.dumps({**ROW, **review}), encoding='utf-8')
                    code, out, err = self.run_cli(lambda _: self.fail('Unexpected GET'), '--against',
                                                  str(path), '--compare-review-details')
                    self.assertEqual((code, out), (1, ''))
                    self.assertIn('review details', err)
            path.write_text(json.dumps({**ROW, 'reviewDetails': valid}), encoding='utf-8')
            for live in (ROW, {**ROW, **valid, 'files': [FILE, FILE]}):
                with self.subTest(live=live):
                    code, out, err = self.run_cli(lambda _: live, '--against', str(path), '--compare-review-details')
                    self.assertEqual((code, out), (1, ''))
                    self.assertIn('review details', err)

    def test_strict_metadata_comparison_requires_against(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            shop.main([PRODUCT, '--compare-review-details'], get=lambda _: self.fail('Unexpected GET'))
        self.assertEqual(exc.exception.code, 2)

    def test_absence_zero_and_malformed_inventory_are_distinct(self):
        missing = shop.inspect(PRODUCT, get=lambda _: ROW)
        zero = shop.inspect(PRODUCT, get=lambda _: {**ROW, 'inventory': {**INVENTORY, 'available': 0}})
        self.assertIsNone(missing['inventory'])
        self.assertEqual(zero['inventory']['available'], 0)
        for malformed in (None, {}, {**INVENTORY, 'available': -1}, {**INVENTORY, 'sold': True}):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                shop.inspect(PRODUCT, get=lambda _: {**ROW, 'inventory': malformed})

    def test_inventory_movement_does_not_change_terms(self):
        old = {**ROW, 'inventory': INVENTORY}
        live = {**ROW, 'inventory': {**INVENTORY, 'available': 0, 'reserved': 9}}
        result = shop.inspect(PRODUCT, previous=old, get=lambda _: live)
        self.assertEqual(result['comparison'], 'match')
        self.assertEqual(result['changedFields'], [])
        self.assertEqual(result['inventory']['available'], 0)

    def test_require_available_preserves_terms_result_and_checks_live_inventory(self):
        cases = (
            ({**ROW, 'inventory': INVENTORY}, 'match', 'available', 0),
            ({**ROW, 'inventory': {**INVENTORY, 'available': 0, 'reserved': 9}},
             'match', 'none_available', 3),
            (ROW, 'match', 'unknown', 3),
            ({**ROW, 'priceAtomic': '20000000000000', 'inventory': INVENTORY},
             'changed', 'available', 3),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            path.write_text(json.dumps({**ROW, 'inventory': INVENTORY}), encoding='utf-8')
            before = path.read_bytes()
            for live, comparison, availability, exit_code in cases:
                with self.subTest(comparison=comparison, availability=availability):
                    calls = []

                    def get(url):
                        calls.append(url)
                        return live

                    code, out, err = self.run_cli(get, '--against', str(path), '--require-available')
                    self.assertEqual((code, err), (exit_code, ''))
                    result = json.loads(out)
                    self.assertEqual(result['comparison'], comparison)
                    self.assertEqual(result['availabilityCheck'], availability)
                    self.assertEqual(calls, [URL])
                    self.assertEqual(path.read_bytes(), before)

    def test_availability_is_opt_in_for_an_existing_terms_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            path.write_text(json.dumps(ROW), encoding='utf-8')
            live = {**ROW, 'inventory': {**INVENTORY, 'available': 0}}
            code, out, err = self.run_cli(lambda _: live, '--against', str(path))
        self.assertEqual((code, err), (0, ''))
        result = json.loads(out)
        self.assertEqual(result['comparison'], 'match')
        self.assertNotIn('availabilityCheck', result)

    def test_require_available_needs_against_and_performs_no_get_on_misuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            for args in ((), ('--save', str(path))):
                with self.subTest(args=args), self.assertRaises(SystemExit) as exc:
                    self.run_cli(lambda _: self.fail('Unexpected GET'), *args, '--require-available')
                self.assertEqual(exc.exception.code, 2)
                self.assertFalse(path.exists())

    def test_require_available_does_not_reclassify_lookup_or_invalid_inventory_errors(self):
        def not_found(url):
            raise HTTPError(url, 404, 'Not Found', Message(), None)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            path.write_text(json.dumps(ROW), encoding='utf-8')
            for get, message in ((not_found, 'HTTP 404'),
                                 (lambda _: {**ROW, 'inventory': None}, 'Invalid inventory')):
                with self.subTest(message=message):
                    code, out, err = self.run_cli(get, '--against', str(path), '--require-available')
                    self.assertEqual((code, out), (1, ''))
                    self.assertIn(message, err)

    def test_cli_flags_changes_even_at_same_native_price(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'saved.json'
            path.write_text(json.dumps(ROW), encoding='utf-8')
            live = {**ROW, 'releaseId': OTHER, 'releaseSequence': 3, 'releaseHash': 'c' * 64,
                    'manifestHash': 'd' * 64}
            code, out, err = self.run_cli(lambda _: live, '--against', str(path))
        self.assertEqual((code, err), (3, ''))
        self.assertEqual(json.loads(out)['changedFields'],
                         ['releaseId', 'releaseSequence', 'releaseHash', 'manifestHash'])

    def test_save_creates_a_snapshot_that_can_be_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            code, out, err = self.run_cli(lambda _: ROW, '--save', str(path))
            self.assertEqual((code, out, err), (0, '', ''))
            before = path.read_bytes()
            self.assertEqual(json.loads(before)['comparison'], 'not_requested')
            code, out, err = self.run_cli(lambda _: ROW, '--against', str(path))
            self.assertEqual((code, err), (0, ''))
            self.assertEqual(json.loads(out)['comparison'], 'match')
            self.assertEqual(path.read_bytes(), before)

    def test_save_refuses_to_replace_a_snapshot_created_during_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            baseline = json.dumps(ROW).encode('utf-8')

            def get(_):
                path.write_bytes(baseline)
                return {**ROW, 'priceAtomic': '20000000000000'}

            code, out, err = self.run_cli(get, '--save', str(path))
            self.assertEqual((code, out), (1, ''))
            self.assertIn('refusing to overwrite', err)
            self.assertEqual(path.read_bytes(), baseline)

    def test_failed_or_invalid_read_does_not_create_save_file(self):
        def not_found(url):
            raise HTTPError(url, 404, 'Not Found', Message(), None)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'reviewed.json'
            for get, message in ((not_found, 'HTTP 404'), (lambda _: {}, 'requested product ID')):
                with self.subTest(message=message):
                    code, out, err = self.run_cli(get, '--save', str(path))
                    self.assertEqual((code, out), (1, ''))
                    self.assertIn(message, err)
                    self.assertFalse(path.exists())

    def test_exact_xno_price_and_same_release_price_change(self):
        price = '100000000000000000000000000001'
        live = {**ROW, 'asset': 'XNO', 'priceAtomic': price}
        result = shop.inspect(PRODUCT, previous=ROW, get=lambda _: live)
        self.assertEqual(result['priceAtomic'], price)
        self.assertEqual(result['changedFields'], ['asset', 'priceAtomic'])

    def test_wrong_product_and_noncanonical_ids_fail_closed(self):
        def unexpected(_):
            self.fail('Should reject bad input before making a request')

        with self.assertRaises(ValueError):
            shop.inspect(PRODUCT.upper(), get=unexpected)
        with self.assertRaises(ValueError):
            shop.inspect(PRODUCT, previous={**ROW, 'productId': OTHER}, get=unexpected)
        with self.assertRaises(ValueError):
            shop.inspect(PRODUCT, get=lambda _: {**ROW, 'productId': OTHER})

    def test_cli_rejects_non_object_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'saved.json'
            path.write_text('null', encoding='utf-8')
            code, out, err = self.run_cli(lambda _: self.fail('Unexpected GET'), '--against', str(path))
        self.assertEqual((code, out), (1, ''))
        self.assertIn('Expected a saved Shop snapshot object', err)

    def test_404_is_not_a_zero_inventory_snapshot(self):
        def not_found(url):
            raise HTTPError(url, 404, 'Not Found', Message(), None)

        code, out, err = self.run_cli(not_found)
        self.assertEqual((code, out), (1, ''))
        self.assertIn('HTTP 404', err)


if __name__ == '__main__':
    unittest.main()
