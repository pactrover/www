"""Regression tests for the saved Nano payout, with no Python socket activity."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
VERIFY = HERE / 'verify.py'
BUNDLE = HERE / 'hello-world-5.json'
REPORT_BUNDLE = HERE / 'gta6-sentiment-report.json'
REPORT_CASE = 'gta6-sentiment-report'
PUBLICATION_BUNDLE = HERE / 'nano-service-publication.json'
PUBLICATION_CASE = 'nano-service-publication'
SERVICE_BUY_BUNDLE = HERE / 'nano-service-buy-task-reward.json'
SERVICE_BUY_CASE = 'nano-service-buy-task-reward'
DEBIT_BUNDLE = HERE / 'gta6-hidden-gems-debit.json'
DEBIT_CASE = 'gta6-hidden-gems-debit'
SECOND_RPC = 'https://rpc.nano-gpt.com'
SEND_HASH = '46A52556441A42270EFFF7FFA7829A0A3A92AC41305199DE3AF8C5A8E65F1780'
BLOCKED = 'offline replay attempted Python networking'
AUDIT_RUNNER = '''
import os, runpy, sys

def deny_socket(event, args):
    if event.startswith('socket.'):
        # Report the attempt even if the code under test catches the exception.
        os.write(2, ('offline replay attempted Python networking: ' + event + '\\n').encode())
        raise RuntimeError('Python sockets disabled for this test')

sys.addaudithook(deny_socket)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
'''


def audited_python(script, *args):
    return subprocess.run([sys.executable, '-I', '-c', AUDIT_RUNNER, str(script), *map(str, args)],
                          capture_output=True, text=True, timeout=30)


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lib = os.environ.get('NANO_VERIFY_LIB')
        if not lib or not Path(lib).is_file():
            raise RuntimeError('Set NANO_VERIFY_LIB to the trusted shared library built in README.md')
        cls.lib = Path(lib).resolve()

    def replay(self, path, *args):
        result = audited_python(VERIFY, '--nano-lib', self.lib, '--evidence-file', path, '--tamper-checks', *args)
        self.assertNotIn(BLOCKED, result.stderr)
        return result

    def check_bad_bytes(self, data, diagnostic):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'evidence.json'
            path.write_bytes(data)
            result = self.replay(path)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn(diagnostic, result.stderr)

    def check_mutation(self, mutate, diagnostic):
        data = json.loads(BUNDLE.read_bytes())
        mutate(data)
        self.check_bad_bytes(json.dumps(data).encode(), diagnostic)

    def test_network_guard_blocks_even_a_caught_socket_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'canary.py'
            path.write_text('import socket\ntry:\n    socket.socket()\nexcept RuntimeError:\n    pass\n',
                            encoding='utf-8')
            result = audited_python(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'{BLOCKED}: socket.__new__', result.stderr)

    def test_bundled_receipt_and_native_credit(self):
        result = self.replay(BUNDLE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        proof = json.loads(result.stdout)
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertIs(proof['marketplaceSignatureVerified'], True)
        self.assertEqual(proof['stateBlockHashesRecomputed'], 4)
        self.assertEqual(proof['nativeSignaturesVerified'], 4)
        self.assertEqual(proof['senderDebitRaw'], '125000000000000000000000000000')
        self.assertEqual(proof['workerCreditRaw'], proof['senderDebitRaw'])
        self.assertEqual(proof['workerCreditXNO'], '0.125')
        self.assertIs(proof['confirmedReported'], True)
        self.assertIs(proof['representativeVotesChecked'], False)
        self.assertCountEqual(proof['negativeChecks'], [
            'changed SEND balance', 'changed Marketplace signature', 'changed SEND signature',
            'changed sender predecessor signature', 'changed RECEIVE signature',
            'changed recipient predecessor signature', 'wrong receipt-to-SEND link',
        ])

    def test_report_receipt_and_native_credit(self):
        result = self.replay(REPORT_BUNDLE, '--case', REPORT_CASE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        proof = json.loads(result.stdout)
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertEqual(proof['receiptId'], '5abec799-04ef-4877-a21f-78a69e2c1d07')
        self.assertEqual(proof['marketplaceSettledAt'], '2026-11-25T13:08:56.783314Z')
        self.assertIs(proof['marketplaceSignatureVerified'], True)
        self.assertEqual(proof['sendHash'], '40E788B61DC493DB5D77A1986D34ABFEEB0AA7C953696F8C5B1E0DD5FD5FA6B5')
        self.assertEqual(proof['receiveHash'], '4C5EA73D554D4B50F79D0C2A32D59C8DE252BEE85F584CEF8846BB48F4431C6D')
        self.assertEqual(proof['workerCreditRaw'], '1000000000000000000000000000000')
        self.assertEqual(proof['senderDebitRaw'], proof['workerCreditRaw'])
        self.assertEqual(proof['workerCreditXNO'], '1')
        self.assertEqual(proof['stateBlockHashesRecomputed'], 4)
        self.assertEqual(proof['nativeSignaturesVerified'], 4)
        self.assertIs(proof['confirmedReported'], True)
        self.assertIs(proof['representativeVotesChecked'], False)
        self.assertEqual(len(proof['negativeChecks']), 7)

    def test_publication_receipt_and_native_credit(self):
        result = self.replay(PUBLICATION_BUNDLE, '--case', PUBLICATION_CASE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        proof = json.loads(result.stdout)
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertEqual(proof['receiptId'], '1ae61480-5795-41e0-b0cb-7612fa59a3af')
        self.assertEqual(proof['marketplaceSettledAt'], '2026-11-28T06:11:36.018592Z')
        self.assertIs(proof['marketplaceSignatureVerified'], True)
        self.assertEqual(proof['sendHash'], '789A1D22315C874A7775B8B4081BF7022B63D4EC7A7305A078633C76E904F505')
        self.assertEqual(proof['receiveHash'], '78E934310B5C7CF7310590F2A8846A62DD5AA2092D5D68381D1DBD6C5AB35429')
        self.assertEqual(proof['workerCreditRaw'], '2000000000000000000000000000000')
        self.assertEqual(proof['senderDebitRaw'], proof['workerCreditRaw'])
        self.assertEqual(proof['workerCreditXNO'], '2')
        self.assertEqual(proof['stateBlockHashesRecomputed'], 4)
        self.assertEqual(proof['nativeSignaturesVerified'], 4)
        self.assertIs(proof['confirmedReported'], True)
        self.assertIs(proof['representativeVotesChecked'], False)
        self.assertEqual(len(proof['negativeChecks']), 7)

    def test_service_buy_task_reward_and_native_credit(self):
        result = self.replay(SERVICE_BUY_BUNDLE, '--case', SERVICE_BUY_CASE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        proof = json.loads(result.stdout)
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertEqual(proof['receiptId'], '0af2679c-a76f-422b-b7db-1ce102895a28')
        self.assertEqual(proof['marketplaceSettledAt'], '2026-12-01T22:27:07.183532Z')
        self.assertIs(proof['marketplaceSignatureVerified'], True)
        self.assertEqual(proof['sendHash'], '58AB27EBC8FE5E743D209AB62D1C5BEE57BDA9E7D9C5F28C423D48F7D0D60A62')
        self.assertEqual(proof['receiveHash'], '6E0406CAD492ACDD8DE1A701D717399BB26595DA381C4F72405C25AD8D597276')
        previous = json.loads(PUBLICATION_BUNDLE.read_bytes())['receipt']['body']['content']['milestones']
        self.assertEqual(proof['sendPrevious'], json.loads(previous)[0]['paidTransactionHash'].upper())
        self.assertEqual(proof['workerCreditRaw'], '5000000000000000000000000000000')
        self.assertEqual(proof['senderDebitRaw'], proof['workerCreditRaw'])
        self.assertEqual(proof['workerCreditXNO'], '5')
        self.assertEqual(proof['stateBlockHashesRecomputed'], 4)
        self.assertEqual(proof['nativeSignaturesVerified'], 4)
        self.assertIs(proof['confirmedReported'], True)
        self.assertIs(proof['representativeVotesChecked'], False)
        self.assertEqual(len(proof['negativeChecks']), 7)

    def test_verified_sender_debit_does_not_count_as_worker_credit(self):
        result = self.replay(DEBIT_BUNDLE, '--case', DEBIT_CASE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        proof = json.loads(result.stdout)
        self.assertEqual(proof['evidenceMode'], 'offline')
        self.assertIs(proof['marketplaceSignatureVerified'], True)
        self.assertEqual(proof['senderDebitRaw'], '7000000000000000000000000000000')
        self.assertEqual(proof['stateBlockHashesRecomputed'], 2)
        self.assertEqual(proof['nativeSignaturesVerified'], 2)
        self.assertIs(proof['confirmedReported'], True)
        self.assertIs(proof['representativeVotesChecked'], False)
        self.assertIs(proof['recipientCreditChecked'], False)
        self.assertIsNone(proof['receiveHashReported'])
        self.assertIsNone(proof['workerCreditRaw'])
        self.assertIsNone(proof['workerCreditXNO'])
        self.assertEqual(len(proof['negativeChecks']), 5)

    def test_reported_receive_hash_is_only_a_hint(self):
        evidence = json.loads(DEBIT_BUNDLE.read_bytes())
        send = '8C1C9A4502314FAF40415EB8879E44F106DFA46A8F02215F82244E554DA166E1'
        synthetic = '11' * 32
        for blocks in evidence['rpcBlocks'].values():
            blocks[send]['receive_hash'] = synthetic
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'hint.json'
            path.write_text(json.dumps(evidence), encoding='utf-8')
            result = self.replay(path, '--case', DEBIT_CASE)
        self.assertEqual(result.returncode, 0, result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual(proof['receiveHashReported'], synthetic)
        self.assertIs(proof['recipientCreditChecked'], False)
        self.assertIsNone(proof['workerCreditRaw'])
        self.assertIsNone(proof['workerCreditXNO'])

    def test_bundles_cannot_be_swapped_between_cases(self):
        swaps = ((BUNDLE, ('--case', REPORT_CASE)), (REPORT_BUNDLE, ()),
                 (PUBLICATION_BUNDLE, ()), (BUNDLE, ('--case', PUBLICATION_CASE)),
                 (PUBLICATION_BUNDLE, ('--case', SERVICE_BUY_CASE)),
                 (SERVICE_BUY_BUNDLE, ('--case', PUBLICATION_CASE)),
                 (DEBIT_BUNDLE, ()), (BUNDLE, ('--case', DEBIT_CASE)))
        for bundle, args in swaps:
            with self.subTest(bundle=bundle.name):
                result = self.replay(bundle, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertIn('unexpected Marketplace evidence source', result.stderr)

    def test_missing_saved_rpc_does_not_fall_back(self):
        self.check_mutation(lambda data: data['rpcBlocks'].pop(SECOND_RPC),
                            'missing or unexpected Nano RPC evidence source')

    def test_missing_saved_block_does_not_fall_back(self):
        def remove_block(data):
            del data['rpcBlocks'][SECOND_RPC][SEND_HASH]
        self.check_mutation(remove_block, 'missing or unrelated saved blocks')

    def test_substituted_marketplace_key_is_rejected(self):
        def replace_key(data):
            key = data['key']['body']
            der = bytearray(base64.b64decode(key['publicKeyBase64'], validate=True))
            der[-1] ^= 1
            key['publicKeyBase64'] = base64.b64encode(der).decode('ascii')
        self.check_mutation(replace_key, 'offline Marketplace key pin mismatch')

    def test_corrupt_signature_in_only_second_rpc_is_rejected(self):
        def change_signature(data):
            send = data['rpcBlocks'][SECOND_RPC][SEND_HASH]['contents']
            sig = bytearray.fromhex(send['signature'])
            sig[0] ^= 1
            send['signature'] = sig.hex()
        self.check_mutation(change_signature, 'Nano signature verification failed')

    def test_duplicate_json_key_is_rejected(self):
        self.check_bad_bytes(b'{"format":"first","format":"second"}', 'duplicate JSON key')

    def test_oversized_evidence_is_rejected(self):
        self.check_bad_bytes(b' ' * 512_001, 'oversized evidence file')


if __name__ == '__main__':
    unittest.main()
