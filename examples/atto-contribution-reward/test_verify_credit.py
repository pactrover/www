"""Offline controls for the exact-Send contribution reward check."""

from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import unittest

from verify_credit import main, native, verify_credit


SEND = '4E97EC4BF8A88265DB389FFD0C3138A9729F49C9EF8BB46E29A232B4CF63F2EC'
CREDIT = '9C55DFF2C4C88DC2233E23F4D8B3002239508E25C6FE6A41EA42E6891FBE11A4'
OTHER_SEND = 'CDC10EB9D66736B00C375695A8E7034C0F88306489042E845306470BD5475A12'
OTHER_CREDIT = '826180D12C185690B4D0850C68D0500887C3F82BC437987C1CC5760D70CCE3E6'
N8N_SEND = 'F77DD9E3397CA0172DD8427124EFE5A05DD7BC69B47E66E3384B573D5D420345'
N8N_CREDIT = '9C31634CD9F27137AFFE294752256F9E341A497AC2920031CFF81AFB65E3C0D5'
RECIPIENT = 'atto://abn2pmx6dc2e43vi5zaatuhor4j6qioztqcdr2vgxivxtcw3vbgwsrztx5rtc'
AMOUNT = '5000000000000'
FIXTURE = Path(__file__).with_name('reward-credit-fixture.json')
OPEN_FIXTURE = Path(__file__).resolve().parents[1] / 'atto-direct-payment' / 'nova-craft-credit.json'


class RewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = json.loads(FIXTURE.read_text(encoding='utf-8'))['responses']

    def load(self, url):
        return self.records[url]  # No HTTP fallback.

    def test_exact_credit(self):
        result = verify_credit(SEND.lower(), CREDIT, RECIPIENT, AMOUNT, load=self.load)
        self.assertEqual((result['sendHash'], result['creditHash']), (SEND, CREDIT))
        self.assertEqual((result['senderDebitAtomic'], result['recipientCreditAtomic']), (AMOUNT, AMOUNT))
        self.assertEqual((result['creditType'], result['creditHeight']), ('RECEIVE', 28))
        self.assertEqual(result['nativeBlockHashesAndSignaturesVerified'], 4)
        self.assertIs(result['consensusIndependentlyVerified'], False)

    def test_same_sender_recipient_and_amount_do_not_make_credit_a_match(self):
        own = native.transaction(SEND, self.load)['block']
        other = native.transaction(OTHER_SEND, self.load)['block']
        for field in ('publicKey', 'receiverPublicKey', 'amount'):
            self.assertEqual(own[field], other[field])
        result = verify_credit(OTHER_SEND, OTHER_CREDIT, RECIPIENT, AMOUNT, load=self.load)
        self.assertEqual((result['recipientCreditAtomic'], result['creditHeight']), (AMOUNT, 25))
        for send, credit in ((SEND, OTHER_CREDIT), (OTHER_SEND, CREDIT)):
            with self.subTest(send=send), self.assertRaisesRegex(ValueError, 'references a different SEND'):
                verify_credit(send, credit, RECIPIENT, AMOUNT, load=self.load)

    def test_n8n_reward(self):
        result = verify_credit(N8N_SEND, N8N_CREDIT, RECIPIENT, '40000000000000', load=self.load)
        self.assertEqual((result['recipientCreditAtomic'], result['creditHeight']), ('40000000000000', 32))

    def test_open_needs_no_recipient_predecessor(self):
        records = json.loads(OPEN_FIXTURE.read_text(encoding='utf-8'))['responses']
        result = verify_credit(
            '6AD065A5823C93809EC88340DD5DECC911D1D4791ADFC65AF8A354F57928F8AB',
            '8CEB0186795BA222110F5E53F082A2845D676D76942A0485C9265499B8E57F90',
            'atto://adyrqzn7y6xywmwxdsvkjwkzhpyekoegmpirqksacxbeijlaoycqrdk4thqoa',
            '12000000000000', load=records.__getitem__,
        )
        self.assertEqual((result['creditType'], result['nativeBlockHashesAndSignaturesVerified']), ('OPEN', 3))
        opening = native.transaction(result['creditHash'], records.__getitem__)
        row = json.dumps(opening).encode() + b'\n'
        found = verify_credit(result['sendHash'], None, result['recipientAddress'], '12000000000000',
                              heights=('1', '1'), load=records.__getitem__, open_history=lambda url: BytesIO(row))
        self.assertEqual(found, dict(result, recipientHistoryFromHeight=1, recipientHistoryToHeight=1,
                                     recipientHistoryRowsScanned=1))

    def test_find_credit_stops_at_exact_reference_and_keeps_hash_checks(self):
        tx = native.transaction(CREDIT, self.load)
        earlier = native.transaction(tx['block']['previous'], self.load)
        reads, streams = [], []

        def load(url):
            reads.append(url)
            self.assertFalse(url.endswith(CREDIT), 'the candidate is already in the stream')
            return self.load(url)

        def history(url):
            streams.append(url)
            return BytesIO(b''.join(json.dumps(t).encode() + b'\n' for t in (earlier, tx)) + b'invalid\n')

        out = StringIO()
        with redirect_stdout(out):
            rc = main(['--send', SEND.lower(), '--find-credit', '27', '29', '--recipient', RECIPIENT,
                       '--amount-atomic', AMOUNT], load=load, open_history=history)
        self.assertEqual(rc, 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report.pop('recipientHistoryFromHeight'), 27)
        self.assertEqual(report.pop('recipientHistoryToHeight'), 29)
        self.assertEqual(report.pop('recipientHistoryRowsScanned'), 2)
        self.assertEqual(report, verify_credit(SEND, CREDIT, RECIPIENT, AMOUNT, load=self.load))
        self.assertEqual(len(reads), 3)
        self.assertTrue(reads[-1].endswith(tx['block']['previous']))
        key = tx['block']['publicKey'].upper()
        self.assertEqual(streams, [f'{native.NODE}/accounts/{key}/transactions/stream?fromHeight=27&toHeight=29'])

    def test_find_credit_does_not_count_other_same_amount_credit(self):
        row = json.dumps(native.transaction(OTHER_CREDIT, self.load)).encode() + b'\n'
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(['--send', SEND, '--find-credit', '25', '25', '--recipient', RECIPIENT,
                       '--amount-atomic', AMOUNT], load=self.load, open_history=lambda url: BytesIO(row))
        self.assertEqual(rc, 1)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('Credit not verified: no matching credit in 1 observed rows', err.getvalue())

    def test_find_credit_verifies_the_streamed_signature(self):
        tx = native.transaction(CREDIT, self.load)
        row = json.dumps(dict(tx, signature=native.flip_hex(tx['signature']))).encode() + b'\n'
        with self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
            verify_credit(SEND, None, RECIPIENT, AMOUNT, heights=('28', '28'),
                          load=self.load, open_history=lambda url: BytesIO(row))

    def test_invalid_or_ambiguous_search_fails_before_reads(self):
        def unexpected(url):
            self.fail(f'unexpected read to {url}')

        for candidate, heights in [(CREDIT, ('1', '2')), (None, ('1', '65')), (None, ('0', '1')),
                                   (None, ('3', '2')), (None, ('01', '2')), (None, None)]:
            with self.subTest(candidate=candidate, heights=heights), self.assertRaises(ValueError):
                verify_credit(SEND, candidate, RECIPIENT, AMOUNT, heights=heights,
                              load=unexpected, open_history=unexpected)

    def test_wrong_amount_does_not_start_history_search(self):
        with self.assertRaisesRegex(ValueError, 'does not match the expected amount'):
            verify_credit(SEND, None, RECIPIENT, '1', heights=('27', '28'), load=self.load,
                          open_history=lambda url: self.fail(f'unexpected read to {url}'))

    def test_wrong_recipient_real_address(self):
        other = native.address(bytes(32))
        with self.assertRaisesRegex(ValueError, 'not addressed to the expected recipient'):
            verify_credit(SEND, CREDIT, other, AMOUNT, load=self.load)

    def test_wrong_amount(self):
        with self.assertRaisesRegex(ValueError, 'does not match the expected amount'):
            verify_credit(SEND, CREDIT, RECIPIENT, '40000000000000', load=self.load)

    def test_bad_arguments_are_rejected_before_public_read(self):
        def unexpected_read(url):
            self.fail(f'unexpected read to {url}')

        for args in ((SEND + ' ', CREDIT, RECIPIENT, AMOUNT), (SEND, 'abc', RECIPIENT, AMOUNT),
                     (SEND, CREDIT, RECIPIENT[:-1] + 'a', AMOUNT), (SEND, CREDIT, RECIPIENT, '0'),
                     (SEND, CREDIT, RECIPIENT, '05000000000000'), (SEND, CREDIT, RECIPIENT, 5.0)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                verify_credit(*args, load=unexpected_read)

    def test_unsigned_credit_never_passes(self):
        def modified(url):
            row = self.load(url)
            if url.endswith(CREDIT):
                row = dict(row, signature=native.flip_hex(row['signature']))
            return row

        with self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
            verify_credit(SEND, CREDIT, RECIPIENT, AMOUNT, load=modified)

    def test_cli_mismatch_does_not_print_success(self):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(['--send', SEND, '--credit', OTHER_CREDIT, '--recipient', RECIPIENT,
                       '--amount-atomic', AMOUNT], load=self.load)
        self.assertEqual(rc, 1)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('Credit not verified: candidate credit references a different SEND', err.getvalue())


if __name__ == '__main__':
    unittest.main()
