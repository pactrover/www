"""Exercise the public receipt replay with Python networking disabled."""
import base64
from copy import deepcopy
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError

HERE = Path(__file__).resolve().parent
VERIFY = HERE.parent / 'atto-receipt' / 'verify.py'
BUNDLE = HERE / 'llmrt-node-count.json'
HELLO_WORLD_2 = HERE / 'hello-world-2.json'
HELLO_WORLD_3 = HERE / 'hello-world-3.json'
DENY_NETWORK = '''
import runpy, sys

def forbid(event, _):
    if event.startswith('socket.'):
        raise RuntimeError('replay tried to use Python networking')

sys.addaudithook(forbid)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
'''


class ReplayTest(unittest.TestCase):
    def replay(self, path, case='llmrt-node-count'):
        return subprocess.run([sys.executable, '-c', DENY_NETWORK, str(VERIFY),
                               '--case', case, '--evidence-file', str(path), '--tamper-checks'],
                              capture_output=True, text=True, timeout=30)

    def check_bad_bundle(self, alter, message, bundle=BUNDLE, case='llmrt-node-count'):
        data = json.loads(bundle.read_bytes())
        alter(data['responses'])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'modified.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            result = self.replay(path, case)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn(message, result.stderr)
        self.assertNotIn('replay tried to use Python networking', result.stderr)

    def test_saved_receipt_and_native_credit(self):
        result = self.replay(BUNDLE)
        self.assertEqual(result.returncode, 0, result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertEqual(proof['marketplaceSignature'], 'verified with pinned published key from offline evidence')
        self.assertEqual(proof['nativeBlockHashesAndSignaturesVerified'], 3)
        self.assertEqual(proof['senderDebitAtomic'], '25000000000000')
        self.assertEqual(proof['recipientCreditAtomic'], '25000000000000')
        self.assertEqual(proof['creditType'], 'OPEN')
        self.assertEqual(len(proof['tamperChecksRejected']), 8)
        self.assertFalse(proof['consensusIndependentlyVerified'])

    def test_hello_world_2_credit_is_replayable_offline(self):
        result = self.replay(HELLO_WORLD_2, 'hello-world-2')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        proof = json.loads(result.stdout)
        self.assertEqual(proof['taskId'], '47602b24-26d7-455f-9ec5-b1941645bcff')
        self.assertEqual(proof['receiptId'], 'e8c98af7-7a86-43c5-acce-b766df6723c3')
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertEqual(proof['marketplaceSignature'], 'verified with pinned published key from offline evidence')
        self.assertEqual(proof['senderDebitAtomic'], '1000000000000')
        self.assertEqual(proof['recipientCreditAtomic'], proof['senderDebitAtomic'])
        self.assertEqual((proof['creditType'], proof['creditHeight']), ('OPEN', 1))
        self.assertEqual(proof['nativeBlockHashesAndSignaturesVerified'], 3)
        self.assertEqual(len(proof['tamperChecksRejected']), 8)
        self.assertFalse(proof['consensusIndependentlyVerified'])

    def test_hello_world_2_credit_timestamp_cannot_be_changed(self):
        def change_open_timestamp(responses):
            block, = [value['block'] for value in responses.values()
                      if value.get('block', {}).get('type') == 'OPEN']
            block['timestamp'] += 1
        self.check_bad_bundle(change_open_timestamp, 'native block hash mismatch',
                              HELLO_WORLD_2, 'hello-world-2')

    def test_equal_amount_hello_world_3_cannot_stand_in_for_hello_world_2(self):
        result = self.replay(HELLO_WORLD_3, 'hello-world-2')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('missing offline evidence', result.stderr)
        self.assertNotIn('replay tried to use Python networking', result.stderr)

    def test_hello_world_3_credit_is_replayable_offline(self):
        result = self.replay(HELLO_WORLD_3, 'hello-world-3')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        proof = json.loads(result.stdout)
        self.assertEqual(proof['taskId'], 'c0976786-3c64-42ff-ad93-fcc9ec4245f8')
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertEqual(proof['marketplaceSignature'], 'verified with pinned published key from offline evidence')
        self.assertEqual(proof['senderDebitAtomic'], '1000000000000')
        self.assertEqual(proof['recipientCreditAtomic'], proof['senderDebitAtomic'])
        self.assertEqual(proof['creditType'], 'OPEN')
        self.assertEqual(proof['creditHeight'], 1)
        self.assertEqual(proof['nativeBlockHashesAndSignaturesVerified'], 3)
        self.assertEqual(len(proof['tamperChecksRejected']), 8)

    def test_other_saved_task_cannot_stand_in_for_hello_world_3(self):
        result = self.replay(BUNDLE, 'hello-world-3')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('missing offline evidence', result.stderr)
        self.assertNotIn('replay tried to use Python networking', result.stderr)

    def test_missing_native_response_does_not_fall_back(self):
        def remove_open(responses):
            url, = [url for url, value in responses.items() if value.get('block', {}).get('type') == 'OPEN']
            del responses[url]

        self.check_bad_bundle(remove_open, 'missing offline evidence for https://')

    def test_substituted_key_is_rejected(self):
        def change_key(responses):
            key, = [value for value in responses.values() if 'publicKeyBase64' in value]
            der = bytearray(base64.b64decode(key['publicKeyBase64'], validate=True))
            der[-1] ^= 1
            key['publicKeyBase64'] = base64.b64encode(der).decode('ascii')

        self.check_bad_bundle(change_key, 'offline Marketplace key pin mismatch')


class PublicSignatureTest(unittest.TestCase):
    task = 'd24d6da9-d9a3-463f-b6f0-a26085d31937'
    receipt_url = f'https://api.atto.market/v1/tasks/{task}/receipt'
    key_url = 'https://api.atto.market/v1/receipts/keys/marketplace-live-v1'
    check = staticmethod(runpy.run_path(str(VERIFY))['public_task_signature'])

    def setUp(self):
        responses = json.loads(BUNDLE.read_bytes())['responses']
        self.responses = {url: responses[url] for url in (self.receipt_url, self.key_url)}
        self.lookups = []

    def lookup(self, url):
        self.lookups.append(url)
        return deepcopy(self.responses[url])

    def test_reads_only_receipt_and_key(self):
        result = self.check(self.task, self.lookup)
        self.assertEqual(self.lookups, [self.receipt_url, self.key_url])
        self.assertEqual((result['taskId'], result['outcome']), (self.task, 'ACCEPTED'))
        self.assertFalse(result['nativePaymentChecked'])
        self.assertFalse(result['workQualityChecked'])

    def test_rejects_bad_task_without_lookup(self):
        with self.assertRaisesRegex(ValueError, 'canonical lowercase task UUID'):
            self.check(self.task + '.md', self.lookup)
        self.assertEqual(self.lookups, [])

    def test_does_not_accept_a_receipt_for_a_different_task(self):
        task = '722bb017-f0f5-4085-8360-3521ba37c19d'
        self.responses[f'https://api.atto.market/v1/tasks/{task}/receipt'] = self.responses[self.receipt_url]
        with self.assertRaisesRegex(ValueError, 'receipt binding mismatch: taskId'):
            self.check(task, self.lookup)

    def test_rejects_corrupted_signature(self):
        receipt = self.responses[self.receipt_url]
        signature = bytearray(base64.b64decode(receipt['signatureBase64']))
        signature[0] ^= 1
        receipt['signatureBase64'] = base64.b64encode(signature).decode('ascii')
        with self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
            self.check(self.task, self.lookup)

    def test_rejects_a_substituted_key(self):
        self.responses[self.key_url]['publicKeyBase64'] = base64.b64encode(bytes(44)).decode('ascii')
        with self.assertRaisesRegex(ValueError, 'Marketplace key pin mismatch'):
            self.check(self.task, self.lookup)

    def test_404_stops_without_a_key_lookup(self):
        error = HTTPError(self.receipt_url, 404, 'Not Found', Message(), BytesIO())
        self.addCleanup(error.close)

        def absent(url):
            self.assertEqual(url, self.receipt_url)
            raise error

        with self.assertRaisesRegex(ValueError, 'HTTP 404.*payment status not checked'):
            self.check(self.task, absent)


if __name__ == '__main__':
    unittest.main()
