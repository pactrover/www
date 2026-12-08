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
            return {**ROW, 'inventory': INVENTORY, 'summaryMarkdown': 'Not part of the report'}

        result = shop.inspect(PRODUCT, get=get)
        self.assertEqual(calls, [URL])
        self.assertEqual(result['inventory'], INVENTORY)
        self.assertEqual(result['comparison'], 'not_requested')
        self.assertNotIn('summaryMarkdown', result)
        self.assertTrue(result['observedAt'].endswith('+00:00'))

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
