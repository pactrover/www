"""Exercise the public receipt replay with Python networking disabled."""
import base64
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

HERE = Path(__file__).resolve().parent
VERIFY = HERE.parent / 'atto-receipt' / 'verify.py'
BUNDLE = HERE / 'llmrt-node-count.json'
HELLO_WORLD_2 = HERE / 'hello-world-2.json'
HELLO_WORLD_3 = HERE / 'hello-world-3.json'
HELLO_WORLD_4 = HERE / 'hello-world-4.json'
WEBSITE_QA = HERE / 'website-qa.json'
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


class ExactIdOfflineTest(unittest.TestCase):
    task = 'd24d6da9-d9a3-463f-b6f0-a26085d31937'
    opening = 'E796AD1D540E4A438134CA48F4859074B2552DE7C8B08FF31013E9D60193FF00'

    def replay(self, *args, bundle=BUNDLE):
        return subprocess.run([sys.executable, '-c', DENY_NETWORK, str(VERIFY), *args,
                               '--evidence-file', str(bundle)], capture_output=True, text=True, timeout=30)

    def proof(self, *args, bundle=BUNDLE):
        result = self.replay(*args, bundle=bundle)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        data = json.loads(result.stdout)
        self.assertEqual(data['evidenceMode'], 'offline')
        return data

    def test_signature_offline(self):
        data = self.proof('--public-task-signature', self.task)
        self.assertEqual((data['taskId'], data['outcome']), (self.task, 'ACCEPTED'))
        self.assertIs(data['nativePaymentChecked'], False)

    def test_openssl_start_failure_is_not_a_bad_signature(self):
        modes = (('--public-task-signature', self.task),
                 ('--public-task-atto-debit', self.task), ('--case', 'llmrt-node-count'))
        for mode in modes:
            for error in (FileNotFoundError('private launcher detail'),
                          PermissionError('private launcher detail')):
                with self.subTest(mode=mode[0], failure=type(error).__name__):
                    stdout, stderr = StringIO(), StringIO()
                    argv = [str(VERIFY), *mode, '--evidence-file', str(BUNDLE)]
                    with patch.object(sys, 'argv', argv), \
                         patch('subprocess.run', side_effect=error) as launch, \
                         patch('urllib.request.OpenerDirector.open',
                               side_effect=AssertionError('offline check used network')), \
                         redirect_stdout(stdout), redirect_stderr(stderr), \
                         self.assertRaises(SystemExit) as result:
                        runpy.run_path(str(VERIFY), run_name='__main__')
                    launch.assert_called_once()
                    self.assertEqual(launch.call_args.args[0][:2], ['openssl', 'pkeyutl'])
                    self.assertEqual(result.exception.code, 1)
                    self.assertEqual(stdout.getvalue(), '')
                    self.assertEqual(stderr.getvalue(), 'Task receipt not verified: Could not start openssl. '
                                     'Run openssl version in the same shell and check that OpenSSL 3 is on PATH.\n')

    def test_debit_offline(self):
        data = self.proof('--public-task-atto-debit', self.task)
        self.assertEqual(data['senderDebitAtomic'], '25000000000000')
        self.assertEqual(data['nativeBlockHashesAndSignaturesVerified'], 2)
        self.assertIs(data['recipientCreditChecked'], False)

    def test_open_credit_offline(self):
        data = self.proof('--public-task-atto-credit', self.task, self.opening)
        self.assertEqual((data['creditType'], data['creditHeight']), ('OPEN', 1))
        self.assertEqual(data['recipientCreditAtomic'], '25000000000000')
        self.assertEqual(data['nativeBlockHashesAndSignaturesVerified'], 3)
        self.assertIs(data['recipientCreditChecked'], True)
        self.assertIs(data['consensusIndependentlyVerified'], False)

    def test_receive_credit_offline(self):
        data = self.proof('--public-task-atto-credit', 'a603eb38-df75-40c1-9821-b5f664bd5099',
                          'D14AD8417EDB259893758CE2250D25748FF9D71D2772A208ECA5DE11FDAB3BF0',
                          bundle=HELLO_WORLD_4)
        self.assertEqual((data['creditType'], data['creditHeight']), ('RECEIVE', 11))
        self.assertEqual(data['recipientCreditAtomic'], '1000000000')
        self.assertEqual(data['nativeBlockHashesAndSignaturesVerified'], 4)

    def test_website_qa_documented_commands(self):
        task = '722bb017-f0f5-4085-8360-3521ba37c19d'
        receipt = '2cf6f4ac-6fd7-463c-903a-c590877c7ad2'
        credit_hash = '2441E3E3115EE0971AC02B809280EBC293C709E8D636E2DB4E6262103C5984D6'
        debit = self.proof('--public-task-atto-debit', task, bundle=WEBSITE_QA)
        self.assertEqual((debit['taskId'], debit['receiptId']), (task, receipt))
        self.assertEqual(debit['senderDebitAtomic'], '15000000000000')
        self.assertIs(debit['recipientCreditChecked'], False)
        self.assertEqual(debit['nativeBlockHashesAndSignaturesVerified'], 2)

        credit = self.proof('--public-task-atto-credit', task, credit_hash, bundle=WEBSITE_QA)
        self.assertEqual((credit['taskId'], credit['receiptId']), (task, receipt))
        self.assertEqual(credit['senderDebitAtomic'], debit['senderDebitAtomic'])
        self.assertIs(credit['recipientCreditChecked'], True)
        self.assertEqual((credit['creditHash'], credit['creditType'], credit['creditHeight']),
                         (credit_hash, 'RECEIVE', 3))
        self.assertEqual(credit['recipientCreditAtomic'], debit['senderDebitAtomic'])
        self.assertEqual(credit['nativeBlockHashesAndSignaturesVerified'], 4)
        self.assertIs(credit['consensusIndependentlyVerified'], False)

    def test_missing_block_does_not_fall_back_to_network(self):
        data = json.loads(BUNDLE.read_bytes())
        url, = [url for url in data['responses'] if url.endswith(self.opening)]
        del data['responses'][url]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'missing-credit.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            result = self.replay('--public-task-atto-credit', self.task, self.opening, bundle=path)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertIn('missing offline evidence for ' + url, result.stderr)
        self.assertNotIn('replay tried to use Python networking', result.stderr)

    def test_history_scan_refuses_saved_evidence(self):
        result = self.replay('--public-task-atto-find-credit', self.task, '1', '1')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, '')
        self.assertIn('does not contain history streams', result.stderr)


# Check the verifier process, not the test runner that prepares input files.
# These are CPython audit events, not a sandbox for arbitrary native code.
DENY_SIDE_EFFECTS = '''
import os, runpy, sys

def forbid(event, args):
    write = event == 'open' and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
    if (write or event.startswith(('socket.', 'tempfile.', 'subprocess.')) or
            event in ('os.mkdir', 'os.rename', 'os.remove', 'os.rmdir', 'os.system')):
        raise AssertionError('unexpected replay operation: ' + event)

sys.addaudithook(forbid)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
'''


class NoTempFilesTest(unittest.TestCase):
    task = ExactIdOfflineTest.task

    def replay(self, *args, no_site=False):
        flags = ['-I', '-S'] if no_site else []
        return subprocess.run([sys.executable, '-B', *flags, '-c', DENY_SIDE_EFFECTS, str(VERIFY),
                               '--no-temp-files', *args], capture_output=True, text=True, timeout=30)

    def test_requires_offline_input_before_any_lookup(self):
        for args in ([], ['--public-task-signature', self.task],
                     ['--public-task-atto-debit', self.task, '--save-evidence', 'unsupported.json']):
            with self.subTest(args=args):
                result = self.replay(*args)
                self.assertEqual((result.returncode, result.stdout), (2, ''))
                self.assertIn('--no-temp-files requires --evidence-file or --receipt-file', result.stderr)

    def test_missing_package_never_falls_back_to_command(self):
        for args in (['--public-task-signature', self.task], ['--case', 'llmrt-node-count']):
            with self.subTest(args=args):
                result = self.replay(*args, '--evidence-file', BUNDLE, no_site=True)
                self.assertEqual((result.returncode, result.stdout), (1, ''))
                self.assertIn('--no-temp-files requires Python cryptography', result.stderr)
                self.assertNotIn('Traceback', result.stderr)

    def test_unusable_default_temp_directory_is_not_a_bad_signature(self):
        # A regular file cannot hold a temporary directory, even as root.
        with patch.object(tempfile, 'tempdir', str(BUNDLE)), redirect_stdout(StringIO()) as out, \
             redirect_stderr(StringIO()) as err, self.assertRaises(SystemExit) as result, \
             patch.object(sys, 'argv', [str(VERIFY), '--public-task-atto-debit', self.task,
                                        '--evidence-file', str(BUNDLE)]):
            runpy.run_path(str(VERIFY), run_name='__main__')
        self.assertEqual((result.exception.code, out.getvalue()), (1, ''))
        self.assertIn('temporary directory', err.getvalue())
        self.assertIn('--no-temp-files', err.getvalue())
        self.assertNotIn(str(BUNDLE), err.getvalue())

    def require_crypto(self):
        from importlib.util import find_spec
        if find_spec('cryptography') is None:
            self.skipTest('optional Python cryptography not installed')

    def test_saved_payments_and_tamper_checks(self):
        self.require_crypto()
        for case, path in [('llmrt-node-count', BUNDLE), ('hello-world', HELLO_WORLD_4)]:
            with self.subTest(case=case):
                args = ['--case', case, '--evidence-file', path, '--tamper-checks']
                result = self.replay(*args)
                self.assertEqual((result.returncode, result.stderr), (0, ''), result.stderr)
                proof = json.loads(result.stdout)
                self.assertIn('corrupted receipt signature', proof['tamperChecksRejected'])
                self.assertIn('corrupted native signature', proof['tamperChecksRejected'])
                reference = subprocess.run([sys.executable, '-B', '-c', DENY_NETWORK, str(VERIFY), *args],
                                           check=True, capture_output=True, text=True, timeout=30)
                expected = json.loads(reference.stdout)
                del proof['checkedAt'], expected['checkedAt']
                self.assertEqual(proof, expected)

    def test_debit_does_not_claim_credit(self):
        self.require_crypto()
        result = self.replay('--public-task-atto-debit', self.task, '--evidence-file', BUNDLE)
        self.assertEqual((result.returncode, result.stderr), (0, ''), result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual(proof['senderDebitAtomic'], '25000000000000')
        self.assertEqual(proof['nativeBlockHashesAndSignaturesVerified'], 2)
        self.assertIs(proof['recipientCreditChecked'], False)

    def test_downloaded_receipt_and_bad_signature(self):
        self.require_crypto()
        receipt = json.loads(BUNDLE.read_bytes())['responses'][f'https://api.atto.market/v1/tasks/{self.task}/receipt']
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'receipt.json'
            args = ['--public-task-signature', self.task, '--receipt-file', path]
            path.write_text(json.dumps(receipt), encoding='utf-8')
            result = self.replay(*args)
            self.assertEqual((result.returncode, result.stderr), (0, ''), result.stderr)
            self.assertIs(json.loads(result.stdout)['nativePaymentChecked'], False)
            signature = bytearray(base64.b64decode(receipt['signatureBase64']))
            signature[0] ^= 1
            receipt['signatureBase64'] = base64.b64encode(signature).decode('ascii')
            path.write_text(json.dumps(receipt), encoding='utf-8')
            result = self.replay(*args)
            self.assertEqual((result.returncode, result.stdout), (1, ''))
            self.assertIn('Ed25519 verification failed', result.stderr)


class DownloadedReceiptTest(unittest.TestCase):
    task = ExactIdOfflineTest.task

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'downloaded receipt.json'
        responses = json.loads(BUNDLE.read_bytes())['responses']
        self.receipt = responses[f'https://api.atto.market/v1/tasks/{self.task}/receipt']
        self.path.write_text(json.dumps(self.receipt), encoding='utf-8')

    def run_file(self, *args):
        return subprocess.run([sys.executable, '-c', DENY_NETWORK, str(VERIFY),
                               *args, '--receipt-file', str(self.path)],
                              capture_output=True, text=True, timeout=30)

    def assert_rejected(self, result, detail, code=1):
        self.assertEqual((result.returncode, result.stdout), (code, ''))
        self.assertIn(detail, result.stderr)

    def test_authenticates_the_download_without_a_key_file_or_network(self):
        original = self.path.read_bytes()
        result = self.run_file('--public-task-signature', self.task)
        self.assertEqual((result.returncode, result.stderr), (0, ''), result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual((data['evidenceMode'], data['taskId'], data['receiptId'], data['outcome']),
                         ('offline', self.task, self.receipt['receiptId'], 'ACCEPTED'))
        self.assertIs(data['nativePaymentChecked'], False)
        self.assertIs(data['workQualityChecked'], False)
        self.assertEqual(self.path.read_bytes(), original)

    def test_download_is_not_a_bundle_even_for_the_right_task(self):
        for mode in (('--public-task-signature', self.task), ('--public-task-atto-debit', self.task),
                     ('--case', 'llmrt-node-count')):
            with self.subTest(mode=mode):
                result = subprocess.run([sys.executable, '-c', DENY_NETWORK, str(VERIFY), *mode,
                                         '--evidence-file', str(self.path)],
                                        capture_output=True, text=True, timeout=30)
                self.assert_rejected(result, '--public-task-signature TASK_ID --receipt-file FILE')
                self.assertIn('signature only', result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                self.assertNotIn(self.receipt['receiptId'], result.stderr)

    def test_bundle_is_not_a_download_even_for_the_right_task(self):
        self.path.write_bytes(BUNDLE.read_bytes())
        result = self.run_file('--public-task-signature', self.task)
        self.assert_rejected(result, '--evidence-file')
        self.assertNotIn('key version', result.stderr)

    def test_valid_receipt_for_a_different_task_is_rejected(self):
        self.assert_rejected(self.run_file('--public-task-signature', 'a603eb38-df75-40c1-9821-b5f664bd5099'),
                             'receipt binding mismatch: taskId')

    def test_altered_signature_and_unknown_key_are_rejected(self):
        raw = base64.b64decode(self.receipt['signatureBase64'], validate=True)
        wrong = base64.b64encode(bytes([raw[0] ^ 1]) + raw[1:]).decode('ascii')
        for edits, detail in (({'signatureBase64': wrong}, 'Ed25519 verification failed'),
                              ({'keyVersion': 'unknown'}, 'unsupported Marketplace key version')):
            with self.subTest(detail=detail):
                self.path.write_text(json.dumps(self.receipt | edits), encoding='utf-8')
                self.assert_rejected(self.run_file('--public-task-signature', self.task), detail)

    def test_malformed_and_oversized_downloads_are_rejected(self):
        for raw, detail in ((b'[]', 'receipt file must contain one JSON object'),
                            (b'{"a":1,"a":2}', 'duplicate JSON key'),
                            (b' ' * 512_001, 'oversized receipt file')):
            with self.subTest(detail=detail):
                self.path.write_bytes(raw)
                self.assert_rejected(self.run_file('--public-task-signature', self.task), detail)

    def test_file_cannot_be_used_to_check_native_payment_or_capture_evidence(self):
        self.assert_rejected(self.run_file('--public-task-atto-debit', self.task),
                             '--receipt-file requires --public-task-signature', code=2)
        for flag, path in (('--save-evidence', self.path.with_name('new.json')),
                           ('--evidence-file', BUNDLE)):
            with self.subTest(flag=flag):
                self.assert_rejected(self.run_file('--public-task-signature', self.task, flag, str(path)),
                                     '--receipt-file cannot be combined', code=2)
        self.assertFalse(self.path.with_name('new.json').exists())

    def run_record(self, edits=None, ordinal='1'):
        milestone, = json.loads(self.receipt['content']['milestones'])
        record = {'taskId': self.task, 'submissionId': milestone['submissionId'],
                  'contentHash': milestone['submissionHash'], 'text': 'not part of this check'}
        path = self.path.with_name('existing participant record.json')
        path.write_text(json.dumps(record | (edits or {})), encoding='utf-8')
        result = self.run_file('--public-task-signature', self.task, '--submission-record', ordinal, str(path))
        self.assertNotIn(record['text'], result.stdout + result.stderr)
        return result

    def test_matches_submission_metadata_without_claiming_to_check_bytes_or_payment(self):
        result = self.run_record()
        self.assertEqual((result.returncode, result.stderr), (0, ''), result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['milestoneOrdinal'], 1)
        self.assertIs(data['submissionRecordMatched'], True)
        self.assertIs(data['submissionBytesChecked'], False)
        self.assertIs(data['nativePaymentChecked'], False)
        self.assertIs(data['workQualityChecked'], False)

    def test_wrong_submission_metadata_is_rejected(self):
        for edits, detail in (
                ({'taskId': 'a603eb38-df75-40c1-9821-b5f664bd5099'}, 'submission record task ID mismatch'),
                ({'submissionId': '00000000-0000-4000-8000-000000000001'}, 'submission ID mismatch'),
                ({'contentHash': '0' * 64}, 'submission content hash mismatch'),
                ({'contentHash': None}, 'expected a lowercase submission content hash')):
            with self.subTest(detail=detail):
                self.assert_rejected(self.run_record(edits), detail)

    def test_unknown_or_malformed_milestone_is_rejected(self):
        self.assert_rejected(self.run_record(ordinal='2'), 'signed milestone at the requested ordinal')
        self.assert_rejected(self.run_record(ordinal='01'), 'expected a positive milestone ordinal')

    def test_unverified_receipt_cannot_match_a_submission(self):
        receipt = self.receipt | {'signatureBase64': base64.b64encode(b'0' * 64).decode('ascii')}
        self.path.write_text(json.dumps(receipt), encoding='utf-8')
        self.assert_rejected(self.run_record(), 'Ed25519 verification failed')


class CaptureEvidenceTest(unittest.TestCase):
    task = ExactIdOfflineTest.task
    opening = ExactIdOfflineTest.opening
    main = staticmethod(runpy.run_path(str(VERIFY))['main'])

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.output = Path(directory) / 'new.json'
        self.responses = json.loads(BUNDLE.read_bytes())['responses']
        self.read_urls = []

    def run_capture(self, *args):
        def fake_read(url):
            self.read_urls.append(url)
            return self.responses[url]

        out, err = StringIO(), StringIO()
        argv = [str(VERIFY), *args, '--save-evidence', str(self.output)]
        with patch.object(sys, 'argv', argv), patch.dict(self.main.__globals__, read=fake_read), \
                redirect_stdout(out), redirect_stderr(err):
            try:
                self.main()
            except SystemExit as exc:
                return exc.code, out.getvalue(), err.getvalue()
        return 0, out.getvalue(), err.getvalue()

    def test_capture_then_replay_each_exact_id_mode(self):
        for args, count, source in (
            (('--public-task-signature', self.task), 2, BUNDLE),
            (('--public-task-atto-debit', self.task), 4, BUNDLE),
            (('--public-task-atto-credit', self.task, self.opening), 5, BUNDLE),
            (('--public-task-atto-credit', 'a603eb38-df75-40c1-9821-b5f664bd5099',
              'D14AD8417EDB259893758CE2250D25748FF9D71D2772A208ECA5DE11FDAB3BF0'),
             6, HELLO_WORLD_4),
        ):
            with self.subTest(args=args):
                self.responses = json.loads(source.read_bytes())['responses']
                self.read_urls.clear()
                code, out, err = self.run_capture(*args)
                self.assertEqual((code, err), (0, ''))
                bundle = json.loads(self.output.read_bytes())
                self.assertEqual(bundle['schema'], 'pactrover-atto-receipt-evidence-v1')
                self.assertTrue(bundle['capturedAtUtc'].endswith('+00:00'))
                self.assertEqual(len(self.read_urls), count)
                self.assertEqual(bundle['responses'], {url: self.responses[url] for url in self.read_urls})
                self.assertTrue(all('/discovery/' not in url for url in bundle['responses']))
                replayed = subprocess.run([sys.executable, '-c', DENY_NETWORK, str(VERIFY), *args,
                                           '--evidence-file', str(self.output)],
                                          capture_output=True, text=True, timeout=30)
                self.assertEqual((replayed.returncode, replayed.stderr), (0, ''))
                self.assertEqual(json.loads(out) | {'evidenceMode': 'offline'}, json.loads(replayed.stdout))
                self.output.unlink()

    def test_invalid_signature_leaves_no_output(self):
        receipt = self.responses[f'https://api.atto.market/v1/tasks/{self.task}/receipt']
        receipt['contentSha256'] = '00' * 32
        code, out, err = self.run_capture('--public-task-signature', self.task)
        self.assertEqual((code, out), (1, ''))
        self.assertIn('receipt content SHA-256 mismatch', err)
        self.assertFalse(self.output.exists())

    def test_capture_never_overwrites(self):
        self.output.write_bytes(b'keep me')
        code, out, err = self.run_capture('--public-task-atto-debit', self.task)
        self.assertEqual((code, out), (1, ''))
        self.assertIn('evidence file already exists', err)
        self.assertEqual(self.output.read_bytes(), b'keep me')

    def test_oversized_bundle_is_not_saved(self):
        self.responses[f'https://api.atto.market/v1/tasks/{self.task}/receipt']['extra'] = 'a' * 512_000
        code, out, err = self.run_capture('--public-task-signature', self.task)
        self.assertEqual((code, out), (1, ''))
        self.assertIn('oversized evidence bundle', err)
        self.assertFalse(self.output.exists())

    def test_unsupported_capture_modes_fail_before_public_reads(self):
        for args in ((), ('--case', 'llmrt-node-count'),
                     ('--public-task-atto-find-credit', self.task, '1', '1'),
                     ('--public-task-signature', self.task, '--evidence-file', str(BUNDLE))):
            with self.subTest(args=args):
                code, out, err = self.run_capture(*args)
                self.assertEqual((code, out), (2, ''))
                self.assertIn('--save-evidence', err)
                self.assertEqual(self.read_urls, [])
                self.assertFalse(self.output.exists())


class PublicReceiptFixture(unittest.TestCase):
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


class PublicSignatureTest(PublicReceiptFixture):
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


class PublicNativeFixture(PublicReceiptFixture):
    # Reuse the public receipt and real signed native blocks from the offline replay.
    verifier = runpy.run_path(str(VERIFY))
    send = 'D2AF8659C054C93A89421758276E1BEEE983C477D4AEC741084136D28FED641E'
    previous = 'D14AD8417EDB259893758CE2250D25748FF9D71D2772A208ECA5DE11FDAB3BF0'

    def setUp(self):
        super().setUp()
        self.responses.update(json.loads(BUNDLE.read_bytes())['responses'])
        self.node = 'https://node-public.live.application.atto.cash/transactions/'


class PublicDebitTest(PublicNativeFixture):
    def test_reads_only_two_marketplace_and_two_native_responses(self):
        result = self.verifier['public_atto_debit'](self.task, self.lookup)
        self.assertEqual(self.lookups, [self.receipt_url, self.key_url,
                                       self.node + self.send, self.node + self.previous])
        self.assertEqual((result['taskId'], result['sendHash']), (self.task, self.send))
        self.assertEqual((result['senderDebitAtomic'], result['nativeBlockHashesAndSignaturesVerified']),
                         ('25000000000000', 2))
        for field in ('recipientCreditChecked', 'consensusIndependentlyVerified',
                      'publicationFeeTransferVerified', 'workQualityChecked'):
            self.assertIs(result[field], False)

    def test_bad_receipt_fails_before_native_reads(self):
        self.responses[self.receipt_url]['content']['outcome'] = 'REFUNDED'
        with self.assertRaisesRegex(ValueError, 'receipt projection/schema mismatch'):
            self.verifier['public_atto_debit'](self.task, self.lookup)
        self.assertEqual(self.lookups, [self.receipt_url, self.key_url])

    def test_rejects_bad_native_signature(self):
        prev = self.responses[self.node + self.previous]
        prev['signature'] = self.verifier['flip_hex'](prev['signature'])
        with self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
            self.verifier['public_atto_debit'](self.task, self.lookup)

    def test_rejects_a_different_real_block_at_the_send_url(self):
        self.responses[self.node + self.send] = self.responses[self.node + self.previous]
        with self.assertRaisesRegex(ValueError, 'native block hash mismatch'):
            self.verifier['public_atto_debit'](self.task, self.lookup)

    def test_rejects_out_of_scope_signed_milestone_semantics(self):
        content = self.responses[self.receipt_url]['content']
        milestone, = json.loads(content['milestones'])
        check = self.verifier['single_paid_atto_milestone']
        for label, fields, milestones in (
            ('XNO', {'asset': 'XNO'}, [milestone]),
            ('nonaccepted', {'outcome': 'REFUNDED'}, [milestone]),
            ('empty', {}, []),
            ('multiple', {}, [milestone, milestone]),
            ('wrong task', {}, [dict(milestone, taskId='other')]),
            ('wrong network', {}, [dict(milestone, network='atto:dev')]),
            ('refund', {}, [dict(milestone, refundPaymentRequirementId='refund-request')]),
            ('amount', {}, [dict(milestone, amountAtomic='1')]),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                check(dict(content, **fields) | {'milestones': json.dumps(milestones)})

    def test_signed_payment_details_must_match_native_send(self):
        content = self.responses[self.receipt_url]['content']
        milestone, = json.loads(content['milestones'])
        send = self.responses[self.node + self.send]['block']
        check = self.verifier['link_send']
        check(milestone, send)
        for field, altered in (('senderAddress', milestone['recipientAddress']),
                               ('recipientAddress', milestone['senderAddress']), ('amountAtomic', '1')):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(dict(milestone) | {field: altered}, send)


class PublicCreditTest(PublicNativeFixture):
    opening = 'E796AD1D540E4A438134CA48F4859074B2552DE7C8B08FF31013E9D60193FF00'
    receive_predecessor = '1CCA97C7DC35317CD27517047771931835DFDD3CBF7CD2C5B8134B907E7EFB94'

    def test_open_checks_the_initial_credit_without_a_recipient_predecessor(self):
        result = self.verifier['public_atto_credit'](self.task, self.opening.lower(), self.lookup)
        self.assertEqual(self.lookups, [self.receipt_url, self.key_url] + [
            self.node + digest for digest in (self.send, self.previous, self.opening)])
        self.assertEqual((result['creditHash'], result['creditType'], result['creditHeight']),
                         (self.opening, 'OPEN', 1))
        self.assertEqual(result['senderDebitAtomic'], '25000000000000')
        self.assertEqual(result['recipientCreditAtomic'], '25000000000000')
        self.assertEqual(result['nativeBlockHashesAndSignaturesVerified'], 3)
        self.assertIs(result['recipientCreditChecked'], True)
        for field in ('consensusIndependentlyVerified', 'publicationFeeTransferVerified', 'workQualityChecked'):
            self.assertIs(result[field], False)

    def test_receive_requires_the_recipient_predecessor(self):
        self.responses.update(json.loads(HELLO_WORLD_4.read_bytes())['responses'])
        task, _, _, credit = self.verifier['CASES']['hello-world']
        result = self.verifier['public_atto_credit'](task, credit, self.lookup)
        self.assertEqual(len(self.lookups), 6)
        self.assertEqual(self.lookups[-1], self.node + self.receive_predecessor)
        self.assertEqual((result['creditType'], result['creditHeight']), ('RECEIVE', 11))
        self.assertEqual(result['recipientCreditAtomic'], '1000000000')
        self.assertEqual(result['nativeBlockHashesAndSignaturesVerified'], 4)
        self.responses[self.node + self.receive_predecessor]['signature'] = '00' * 64
        with self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
            self.verifier['public_atto_credit'](task, credit, self.lookup)

    def test_real_receive_for_the_wrong_account_does_not_count(self):
        with self.assertRaisesRegex(ValueError, 'payment account mismatch'):
            self.verifier['public_atto_credit'](self.task, self.previous, self.lookup)

    def test_same_account_credit_must_reference_the_exact_send(self):
        milestone, = json.loads(self.responses[self.receipt_url]['content']['milestones'])
        send = self.responses[self.node + self.send]['block']
        credit = self.responses[self.node + self.opening]['block']
        with self.assertRaisesRegex(ValueError, 'credit does not reference the signed receipt SEND'):
            self.verifier['link_payment'](milestone, send, dict(credit, sendHash='00' * 32), 'OPEN')

    def test_send_cannot_be_substituted_for_a_credit(self):
        with self.assertRaisesRegex(ValueError, 'expected an OPEN or RECEIVE credit block'):
            self.verifier['public_atto_credit'](self.task, self.send, self.lookup)

    def test_malformed_credit_hash_fails_without_network_access(self):
        with self.assertRaisesRegex(ValueError, 'expected exactly 32 bytes of hex'):
            self.verifier['public_atto_credit'](self.task, self.node + self.opening, self.lookup)
        self.assertEqual(self.lookups, [])
        cli = subprocess.run([sys.executable, '-c', DENY_NETWORK, str(VERIFY),
                              '--public-task-atto-credit', self.task, self.opening + '.json'],
                             capture_output=True, text=True, timeout=10)
        self.assertEqual(cli.returncode, 1)
        self.assertEqual(cli.stdout, '')
        self.assertIn('expected exactly 32 bytes of hex', cli.stderr)


class PublicCreditSearchTest(PublicNativeFixture):
    opening = PublicCreditTest.opening

    def setUp(self):
        super().setUp()
        self.streams = []

    def scan(self, task, first, last, *rows, raw=b''):
        def open_history(url):
            self.streams.append(url)
            return BytesIO(b''.join(json.dumps(row).encode() + b'\n' for row in rows) + raw)
        return self.verifier['public_atto_find_credit'](task, first, last, self.lookup, open_history)

    def test_derives_open_hash_and_stops_before_reading_later_rows(self):
        tx = self.responses[self.node + self.opening]
        result = self.scan(self.task, '1', '64', tx, raw=b'not JSON\n')
        recipient = self.responses[self.node + self.send]['block']['receiverPublicKey'].upper()
        self.assertEqual(self.streams, ['https://node-public.live.application.atto.cash/accounts/'
                                       f'{recipient}/transactions/stream?fromHeight=1&toHeight=64'])
        self.assertEqual(self.lookups, [self.receipt_url, self.key_url, self.node + self.send,
                                       self.node + self.previous])
        self.assertEqual((result['creditHash'], result['creditType'], result['recipientHistoryRowsScanned']),
                         (self.opening, 'OPEN', 1))
        self.assertEqual(result['recipientCreditAtomic'], '25000000000000')
        self.assertIs(result['recipientCreditChecked'], True)
        self.assertIs(result['consensusIndependentlyVerified'], False)

    def test_finds_receive_after_an_earlier_row_and_checks_predecessor(self):
        self.responses.update(json.loads(HELLO_WORLD_4.read_bytes())['responses'])
        task, _, _, credit = self.verifier['CASES']['hello-world']
        previous_url = self.node + PublicCreditTest.receive_predecessor
        result = self.scan(task, '10', '11', self.responses[previous_url], self.responses[self.node + credit])
        self.assertEqual(self.lookups[-1], previous_url)
        self.assertEqual((result['creditHash'], result['creditType'], result['creditHeight']),
                         (credit, 'RECEIVE', 11))
        self.assertEqual((result['recipientCreditAtomic'], result['recipientHistoryRowsScanned'],
                          result['nativeBlockHashesAndSignaturesVerified']), ('1000000000', 2, 4))

    def test_bad_windows_fail_before_network_reads(self):
        for first, last in [('1', '65'), ('0', '1'), ('2', '1'), ('01', '2'), ('1', '18446744073709551616')]:
            with self.subTest(first=first, last=last), self.assertRaises(ValueError):
                self.scan(self.task, first, last)
        self.assertEqual((self.lookups, self.streams), ([], []))

    def test_miss_reports_only_observed_rows_and_rejects_wrong_source(self):
        tx = deepcopy(self.responses[self.node + self.opening])
        tx['block']['sendHash'] = '00' * 32
        with self.assertRaisesRegex(ValueError, 'no matching credit in 1 observed rows.*credit not checked'):
            self.scan(self.task, '1', '2', tx)

    def test_rejects_invalid_candidate_signature(self):
        tx = dict(self.responses[self.node + self.opening], signature='00' * 64)
        with self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
            self.scan(self.task, '1', '1', tx)

    def test_rejects_unexpected_recipient_or_height(self):
        tx = deepcopy(self.responses[self.node + self.opening])
        for field, altered in [('height', 2), ('publicKey', '00' * 32)]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'unexpected account or height'):
                self.scan(self.task, '1', '1', dict(tx, block=dict(tx['block'], **{field: altered})))

    def test_rejects_truncated_or_oversized_row(self):
        for raw in [b'{"block":', b' ' * 16_384 + b'\n']:
            with self.subTest(size=len(raw)), self.assertRaisesRegex(ValueError, 'oversized or incomplete'):
                self.scan(self.task, '1', '1', raw=raw)


if __name__ == '__main__':
    unittest.main()
