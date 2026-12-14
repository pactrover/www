"""Use actual equal payments, including the two valid but crossed credits."""
import unittest
from unittest.mock import patch

import compare_credits as example


class RepeatCreditTests(unittest.TestCase):
    def setUp(self):
        for name in ('socket.getaddrinfo', 'socket.create_connection', 'verify.native.read'):
            guard = patch(name, side_effect=AssertionError('unexpected network access'))
            guard.start()
            self.addCleanup(guard.stop)
        self.load = example.offline_reader(example.SAVED)
        self.send4, self.receive4 = example.PILOTS[4]
        self.send5, self.receive5 = example.PILOTS[5]

    def test_only_exact_source_distinguishes_the_two_candidates(self):
        result = example.compare(self.load)
        self.assertEqual(result['verified_blocks'], 7)
        rows = result['payments']
        self.assertEqual([(r['issue'], r['send'], r['exact_receive'], r['receive_height']) for r in rows],
                         [(4, self.send4, self.receive4, 2), (5, self.send5, self.receive5, 3)])
        for row in rows:
            self.assertCountEqual(row['recipient_and_amount_candidates'], [self.receive4, self.receive5])
            self.assertEqual(row['sender_debit_atomic'], 6_000_000_000_000)
            self.assertEqual(row['recipient_credit_atomic'], 6_000_000_000_000)

    def test_swapping_valid_receives_fails_even_with_both_signatures_intact(self):
        crossed = {4: (self.send4, self.receive5), 5: (self.send5, self.receive4)}
        with patch.object(example, 'PILOTS', crossed), self.assertRaisesRegex(ValueError, 'exact credit'):
            example.compare(self.load)

    def test_signed_blocks_cannot_detect_relabeling_both_whole_pairs(self):
        # Change the trusted off-chain assignment, not a byte of either transfer.
        relabeled = {4: (self.send5, self.receive5), 5: (self.send4, self.receive4)}
        with patch.object(example, 'PILOTS', relabeled):
            rows = example.compare(self.load)['payments']
        self.assertEqual([(r['issue'], r['receive_height']) for r in rows], [(4, 3), (5, 2)])

    def test_neither_pin_can_be_reused(self):
        for pair in [(self.send4, self.receive5), (self.send5, self.receive4)]:
            with self.subTest(pair=pair), patch.dict(example.PILOTS, {5: pair}):
                with self.assertRaisesRegex(ValueError, 'reused payment pin'):
                    example.compare(self.load)

    def test_missing_sender_predecessor_cannot_be_skipped(self):
        prior = example.native.transaction(self.send5, self.load)['block']['previous']

        def incomplete(url):
            if url.endswith('/' + prior):
                raise ValueError('missing predecessor')
            return self.load(url)

        with self.assertRaisesRegex(ValueError, 'missing predecessor'):
            example.compare(incomplete)

    def test_every_record_needs_a_valid_signature(self):
        urls = set()

        def record(url):
            urls.add(url)
            return self.load(url)

        example.compare(record)
        self.assertEqual(len(urls), 7)
        for target in urls:
            def altered(url):
                tx = self.load(url)
                if url == target:
                    return dict(tx, signature=example.native.flip_hex(tx['signature']))
                return tx

            with self.subTest(url=target), self.assertRaisesRegex(ValueError, 'Ed25519 verification failed'):
                example.compare(altered)


if __name__ == '__main__':
    unittest.main()
