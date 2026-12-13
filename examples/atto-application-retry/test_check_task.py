import contextlib
from copy import deepcopy
from datetime import datetime, timezone
from email.message import Message
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

from check_task import API, inspect, main

TASK = '00000000-0000-4000-8000-000000000001'
OTHER = '00000000-0000-4000-8000-000000000002'
NOW = datetime(2026, 12, 9, 19, tzinfo=timezone.utc)


def fixture(**changes):
    return {'taskId': TASK, 'requesterAgentId': OTHER, 'state': 'OPEN', 'version': 1,
            'asset': 'ATTO', 'grossAtomic': '12000000000000', 'title': 'First run',
            'description': 'Read public data', 'deliverable': 'One note', 'acceptanceTerms': 'Include UTC',
            'applicationClosesAt': '2026-12-09T20:00:00Z', 'dueAt': '2026-12-12T19:00:00Z',
            'milestones': [{'title': title, 'amountAtomic': '6000000000000',
                            'deliverable': 'Note', 'acceptanceTerms': 'State the result'}
                           for title in ('Browser', 'CLI')], 'milestoneCount': 2, **changes}


def checked(row, previous=None):
    return inspect(TASK, get=lambda _: row, clock=lambda: NOW, previous=previous)


class TaskCheckTests(unittest.TestCase):
    def test_reads_exact_detail_once_and_ignores_nonterms(self):
        urls = []

        def get(url):
            urls.append(url)
            return fixture(applicationCount=51, indicativePrice={'usd': {'price': '2.04'}})

        result = inspect(TASK, get=get, clock=lambda: NOW, previous=fixture(applicationCount=4))
        self.assertEqual(urls, [f'{API}/{TASK}?includeDetails=true'])
        self.assertEqual(result['comparison'], 'match')
        self.assertEqual(result['applicationWindow'], 'before_cutoff')
        self.assertEqual(result['changedFields'], [])
        self.assertEqual(result['changes'], [])

    def test_displays_full_worker_budget_without_deducting_the_fee(self):
        row = fixture(grossAtomic='1000000001', feeAtomic='1000000')
        row['milestones'][0]['amountAtomic'] = '1000000000'
        row['milestones'][1]['amountAtomic'] = '1'
        result = checked(row)
        self.assertEqual(result['budgetDisplay'], {
            'current': {'workerBudget': '1.000000001 ATTO', 'milestones': ['1 ATTO', '0.000000001 ATTO']},
            'saved': None,
        })
        self.assertEqual(result['grossAtomic'], '1000000001')
        self.assertEqual(result['milestones'], row['milestones'])

    def test_rebuilds_both_displays_from_terms_not_cached_or_supplied_labels(self):
        old = fixture()
        expected = {'workerBudget': '12000 ATTO', 'milestones': ['6000 ATTO', '6000 ATTO']}
        live = fixture(budgetDisplay={'current': 'untrusted'})
        self.assertEqual(checked(live, old)['budgetDisplay']['saved'], expected)
        old['budgetDisplay'] = {'current': 'stale'}
        report = checked(live, old)
        self.assertEqual(report['budgetDisplay'], {'current': expected, 'saved': expected})
        self.assertEqual(report['comparison'], 'match')
        self.assertEqual(report['changes'], [])

    def test_same_atomic_digits_use_each_snapshots_own_asset(self):
        old = fixture(grossAtomic='2')
        for milestone in old['milestones']:
            milestone['amountAtomic'] = '1'
        result = checked({**old, 'asset': 'XNO'}, old)
        self.assertEqual(result['changedFields'], ['asset'])
        self.assertEqual(result['budgetDisplay']['saved']['workerBudget'], '0.000000002 ATTO')
        self.assertEqual(result['budgetDisplay']['current']['workerBudget'], '0.000000000000000000000000000002 XNO')

    def test_rejects_noncanonical_or_numeric_amounts_before_formatting(self):
        for value in (1, 1.0, True, '01', '-1', '+1', '1.0', '1e3', '１', '1\n'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                row = fixture(grossAtomic='2')
                row['milestones'][0]['amountAtomic'] = value
                row['milestones'][1]['amountAtomic'] = '1'
                checked(row)

    def test_rechecks_version_terms_and_milestone_order(self):
        baseline = fixture()
        live = deepcopy(baseline)
        live.update(version=2, acceptanceTerms='Include UTC and status')
        live['milestones'].reverse()
        changed = checked(live, baseline)
        self.assertEqual(changed['comparison'], 'changed')
        self.assertEqual(changed['changedFields'], ['version', 'acceptanceTerms', 'milestones'])
        self.assertEqual([m['title'] for m in changed['milestones']], ['CLI', 'Browser'])
        self.assertEqual(changed['changes'], [
            {'path': ['version'], 'before': 1, 'after': 2},
            {'path': ['acceptanceTerms'], 'before': 'Include UTC', 'after': 'Include UTC and status'},
            {'path': ['milestones', 1, 'title'], 'before': 'Browser', 'after': 'CLI'},
            {'path': ['milestones', 2, 'title'], 'before': 'CLI', 'after': 'Browser'},
        ])

    def test_change_points_to_exact_milestone_amount_and_acceptance(self):
        baseline = fixture(asset='XNO', grossAtomic='125000000000000000000000000000')
        baseline['milestones'][0]['amountAtomic'] = '50000000000000000000000000000'
        baseline['milestones'][1]['amountAtomic'] = '75000000000000000000000000000'
        live = deepcopy(baseline)
        live['milestones'][0]['amountAtomic'] = '49999999999999999999999999999'
        live['milestones'][1].update(amountAtomic='75000000000000000000000000001',
                                   acceptanceTerms='State the result and quote the first error')
        result = checked(live, baseline)
        self.assertEqual(result['budgetDisplay'], {
            'saved': {'workerBudget': '0.125 XNO', 'milestones': ['0.05 XNO', '0.075 XNO']},
            'current': {'workerBudget': '0.125 XNO', 'milestones': [
                '0.049999999999999999999999999999 XNO', '0.075000000000000000000000000001 XNO']},
        })
        self.assertEqual(result['changes'], [
            {'path': ['milestones', 1, 'amountAtomic'], 'before': '50000000000000000000000000000',
             'after': '49999999999999999999999999999'},
            {'path': ['milestones', 2, 'amountAtomic'], 'before': '75000000000000000000000000000',
             'after': '75000000000000000000000000001'},
            {'path': ['milestones', 2, 'acceptanceTerms'], 'before': 'State the result',
             'after': 'State the result and quote the first error'},
        ])

    def test_added_or_removed_milestone_uses_the_whole_row(self):
        initial = fixture()
        expanded = deepcopy(initial)
        new_row = {**initial['milestones'][-1], 'title': 'Independent check'}
        expanded['milestones'].append(new_row)
        expanded.update(grossAtomic='18000000000000', milestoneCount=3)
        self.assertEqual(checked(expanded, initial)['changes'][-1],
                         {'path': ['milestones', 3], 'before': None, 'after': new_row})
        self.assertEqual(checked(initial, expanded)['changes'][-1],
                         {'path': ['milestones', 3], 'before': new_row, 'after': None})
        self.assertIsNone(checked(initial)['changes'])

    def test_does_not_confuse_cutoff_with_delivery_deadline(self):
        for cutoff in ('2026-12-09T18:59:59Z', '2026-12-09T14:00:00-05:00'):
            with self.subTest(cutoff=cutoff):
                row = fixture(applicationClosesAt=cutoff, dueAt='2026-12-12T19:00:00Z')
                self.assertEqual(checked(row, row)['comparison'], 'match')
                self.assertEqual(checked(row, row)['applicationWindow'], 'cutoff_reached')

    def test_open_without_cutoff_is_not_nonopen(self):
        self.assertEqual(checked(fixture(applicationClosesAt=None))['applicationWindow'], 'no_cutoff_listed')
        self.assertEqual(checked(fixture(applicationClosesAt=None, state='CANCELLED'))['applicationWindow'],
                         'not_open')

    def test_rejects_bad_task_id_and_mismatched_baseline_before_fetch(self):
        never_fetch = lambda _: self.fail('unexpected fetch')
        for task_id, old in ((TASK + ' ', None), (TASK, fixture(taskId=OTHER))):
            with self.assertRaises(ValueError):
                inspect(task_id, previous=old, get=never_fetch)

    def test_rejects_missing_or_malformed_terms(self):
        missing_cutoff = fixture()
        del missing_cutoff['applicationClosesAt']
        bad_milestone = fixture()
        del bad_milestone['milestones'][0]['acceptanceTerms']
        for row in (missing_cutoff, bad_milestone, fixture(taskId=OTHER), fixture(version=True),
                    fixture(milestones=[]), fixture(grossAtomic='12000000000001'), fixture(milestoneCount=1),
                    fixture(asset=[]), fixture(asset='XNO '), fixture(asset='USD'),
                    fixture(state='UNKNOWN'), fixture(applicationClosesAt='2026-12-09T19:00:00')):
            with self.assertRaises(ValueError):
                checked(row)

    def test_cli_save_compare_stop_and_never_overwrite(self):
        row = fixture(applicationClosesAt=None)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'reviewed.json'
            args = [TASK, '--save', str(file)]
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(args, get=lambda _: row), 0)
                original = file.read_bytes()
                self.assertEqual(main(args, get=lambda _: fixture(version=2)), 1)
                self.assertEqual(file.read_bytes(), original)
            for live, expected in ((row, 0), ({**row, 'version': 2}, 3), ({**row, 'state': 'CANCELLED'}, 3),
                                   ({**row, 'applicationClosesAt': '2000-01-01T00:00:00Z'}, 3)):
                with self.subTest(expected=expected), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main([TASK, '--against', str(file)], get=lambda _: live), expected)
                    self.assertEqual(json.loads(out.getvalue())['version'], live['version'])
            self.assertEqual(file.read_bytes(), original)

    def test_cli_failed_http_emits_no_report_or_baseline(self):
        def fail(url):
            raise HTTPError(url, 404, 'Not found', Message(), None)

        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'invalid.json'
            with contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([TASK, '--save', str(file)], get=fail), 1)
            self.assertFalse(file.exists())
            self.assertEqual(out.getvalue(), '')
            self.assertIn('HTTP 404', err.getvalue())
