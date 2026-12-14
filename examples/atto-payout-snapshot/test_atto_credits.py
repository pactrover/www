"""Offline regression checks using the four ATTO credits already in this repository."""
import subprocess
import sys
import unittest
from unittest.mock import patch

import check_atto_credits as credits


class DatedCredits(unittest.TestCase):
    def setUp(self):
        self.snapshot = credits.dated_snapshot()
        self.rows = {row['taskId']: row for row in self.snapshot['rows']}
        self.cases = credits.V['CASES']
        self.unknown, = [i for i in self.rows if self.rows[i]['payment'] is None]

    def test_manifest(self):
        payments = [row['payment'] for row in self.rows.values() if row['payment'] is not None]
        self.assertEqual(len(self.rows), 9)
        self.assertEqual(len(payments), 8)
        self.assertEqual(self.rows[self.unknown]['receiptHttpStatus'], 404)
        self.assertEqual(sum(int(p['recipientCreditAtomic']) for p in payments), 70001000000000)
        for field in ('receiptId', 'sendHash', 'creditHash'):
            self.assertEqual(len({p[field] for p in payments}), 8)
        self.assertIn(credits.SURVEY, self.rows)

    def subset(self):
        cache, rows = {}, [self.rows[self.unknown]]
        for name, (task_id, *_) in self.cases.items():
            filename = 'hello-world-4' if name == 'hello-world' else name
            path = credits.HERE.parent / 'atto-receipt-offline' / (filename + '.json')
            cache.update(credits.V['parse'](path.read_bytes())['responses'])
            rows.append(self.rows[task_id])
        return dict(self.snapshot, rows=rows, verifiedCredits=4, visibleCompletedRows=5,
                    creditSumAtomic='27001000000000'), cache

    def test_signed_subset_does_not_fetch_unknown(self):
        subset, cache = self.subset()
        result = credits.check(subset, cache.__getitem__)
        self.assertEqual(result['byCreditType'], {'OPEN': 3, 'RECEIVE': 1})
        self.assertEqual(result['verifiedCredits'], 4)
        self.assertEqual(result['unknownInSnapshot'], [self.unknown])
        self.assertFalse(result['historyAnd404Rechecked'])
        self.assertFalse(result['sameAccountSameAmountWrongSendRejected'])

    def test_mismatched_time_and_sum(self):
        subset, cache = self.subset()
        subset['creditSumAtomic'] = '0'
        with self.assertRaisesRegex(ValueError, 'sum disagree'):
            credits.check(subset, cache.__getitem__)
        subset['rows'][1]['payment']['creditBlockTimeUtc'] = 'wrong'
        with self.assertRaisesRegex(ValueError, 'creditBlockTimeUtc mismatch'):
            credits.check(subset, cache.__getitem__)

    def test_equal_amount_from_another_payment_is_not_a_match(self):
        _, cache = self.subset()
        task_id = self.cases['hello-world-2'][0]
        payment = self.rows[task_id]['payment']
        other = self.rows[self.cases['hello-world-3'][0]]['payment']
        self.assertEqual(payment['recipientCreditAtomic'], other['recipientCreditAtomic'])
        payment['creditHash'] = other['creditHash']
        with self.assertRaisesRegex(ValueError, 'payment account mismatch|does not reference'):
            credits.check_payment(task_id, payment, cache.__getitem__)

    def test_duplicate_task(self):
        subset, cache = self.subset()
        subset['rows'].insert(2, subset['rows'][1])
        with self.assertRaisesRegex(ValueError, 'duplicate taskId'):
            credits.check(subset, cache.__getitem__)

    def test_duplicate_payment(self):
        for field in ('receiptId', 'sendHash', 'creditHash'):
            subset, _ = self.subset()
            one = subset['rows'][1]['payment']
            two = dict(subset['rows'][2]['payment'], **{field: one[field]})
            with self.subTest(field=field), patch.object(credits, 'check_payment', side_effect=[one, two]):
                with self.assertRaisesRegex(ValueError, 'duplicate ' + field):
                    credits.check(subset, None)

    def test_incomplete_bundle_prints_no_total(self):
        path = credits.HERE.parent / 'atto-receipt-offline' / 'hello-world-4.json'
        proc = subprocess.run([sys.executable, credits.__file__, '--evidence-file', path],
                              capture_output=True, timeout=15)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(b'missing offline evidence', proc.stderr)
        self.assertEqual(proc.stdout, b'')


if __name__ == '__main__':
    unittest.main()
