#!/usr/bin/env python3
"""Read and recheck a public Marketplace task without applying."""

import argparse
from datetime import datetime, timezone
from itertools import zip_longest
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler, Request
from uuid import UUID

API = 'https://api.atto.market/v1/tasks'
TERMS = ('taskId', 'requesterAgentId', 'state', 'version', 'asset', 'grossAtomic',
         'applicationClosesAt', 'dueAt', 'title', 'description', 'deliverable',
         'acceptanceTerms', 'milestones')
MILESTONE = ('title', 'amountAtomic', 'deliverable', 'acceptanceTerms')
STATES = ('OPEN', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'EXPIRED')
DECIMALS = {'ATTO': 9, 'XNO': 30}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url):
    request = Request(url, headers={'Accept': 'application/json'}, method='GET')
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        if response.status != 200:
            raise ValueError(f'Expected HTTP 200, got {response.status}')
        return json.load(response)


def check_uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('Expected an exact lowercase UUID')


def parse_date(value, field):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
            r'(\.[0-9]{1,6})?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])', value):
        raise ValueError(f'Invalid offset-aware timestamp for {field}')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def amount(value):
    if not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]*', value):
        raise ValueError('Expected a positive decimal atomic amount as a string')
    return int(value)


def task_terms(row, task_id):
    if not isinstance(row, dict) or row.get('taskId') != task_id:
        raise ValueError('Expected the requested task ID')
    if any(field not in row for field in TERMS):
        raise ValueError('Missing task terms or ordered milestones')
    check_uuid(row['requesterAgentId'])
    if not isinstance(row['asset'], str) or row['asset'] not in DECIMALS or row['state'] not in STATES:
        raise ValueError('Unexpected task asset or state')
    if type(row['version']) is not int or row['version'] < 0:
        raise ValueError('Invalid task version')
    for key in ('applicationClosesAt', 'dueAt'):
        parse_date(row[key], key)
    if any(not isinstance(row[key], str) for key in ('title', 'description', 'deliverable', 'acceptanceTerms')):
        raise ValueError('Invalid task brief')
    raw = row['milestones']
    if not isinstance(raw, list) or not raw:
        raise ValueError('Expected a nonempty ordered milestones array')
    if 'milestoneCount' in row and (type(row['milestoneCount']) is not int or row['milestoneCount'] != len(raw)):
        raise ValueError('Milestone count disagrees with the array')
    if any(not isinstance(m, dict) or any(not isinstance(m.get(k), str) for k in MILESTONE) for m in raw):
        raise ValueError('Invalid milestone terms')
    if sum(amount(m['amountAtomic']) for m in raw) != amount(row['grossAtomic']):
        raise ValueError('Milestone amounts do not sum to the worker budget')
    terms = {key: row[key] for key in TERMS}
    terms['milestones'] = [{key: m[key] for key in MILESTONE} for m in raw]
    return terms


def render_native(digits, asset):
    """Format validated atomic strings without floating point."""
    places = DECIMALS[asset]
    padded = digits.zfill(places + 1)
    whole, fraction = padded[:-places], padded[-places:].rstrip('0')
    value = f'{whole}.{fraction}' if fraction else whole
    return f'{value} {asset}'


def budget_display(terms):
    """Format validated terms only; never compare or trust saved labels."""
    asset = terms['asset']
    return {'workerBudget': render_native(terms['grossAtomic'], asset),
            'milestones': [render_native(m['amountAtomic'], asset) for m in terms['milestones']]}


def application_window(row, now):
    cutoff = parse_date(row['applicationClosesAt'], 'applicationClosesAt')
    if row['state'] != 'OPEN':
        return 'not_open'
    if cutoff is None:
        return 'no_cutoff_listed'
    return 'cutoff_reached' if now >= cutoff else 'before_cutoff'


def term_changes(before, after):
    for field in TERMS:
        old, new = before[field], after[field]
        if old == new:
            continue
        if field != 'milestones':
            yield {'path': [field], 'before': old, 'after': new}
            continue
        for position, (previous, current) in enumerate(zip_longest(old, new), start=1):
            path = [field, position]
            if previous is None or current is None:
                yield {'path': path, 'before': previous, 'after': current}
            else:
                for key in MILESTONE:
                    if previous[key] != current[key]:
                        yield {'path': [*path, key], 'before': previous[key], 'after': current[key]}


def inspect(task_id, *, previous=None, get=fetch, clock=lambda: datetime.now(timezone.utc)):
    check_uuid(task_id)
    old = None if previous is None else task_terms(previous, task_id)
    live = task_terms(get(f'{API}/{task_id}?includeDetails=true'), task_id)
    now = clock()
    window = application_window(live, now)
    changes = None if old is None else list(term_changes(old, live))
    changed = None if changes is None else list(dict.fromkeys(change['path'][0] for change in changes))
    display = {'current': budget_display(live), 'saved': None if old is None else budget_display(old)}
    return {'budgetDisplay': display, **live,
            'observedAt': now.isoformat(), 'listingUrl': f'https://atto.market/tasks/{task_id}',
            'applicationWindow': window, 'changedFields': changed, 'changes': changes,
            'comparison': 'not_requested' if changed is None else 'changed' if changed else 'match'}


def main(argv=None, *, get=fetch):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task_id', help='UUID from the exact public task URL')
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument('--save', type=Path, help='Write a baseline to a new file without overwriting')
    flags.add_argument('--against', type=Path, help='Compare with this saved task baseline')
    args = parser.parse_args(argv)
    try:
        previous = None
        if args.against is not None:
            with args.against.open(encoding='utf-8') as file:
                previous = json.load(file)
            if not isinstance(previous, dict):
                raise ValueError('Expected a saved task object')
        report = inspect(args.task_id, previous=previous, get=get)
        output = json.dumps(report, indent=2) + '\n'
        if args.save is None:
            sys.stdout.write(output)
        else:
            with args.save.open('x', encoding='utf-8', newline='\n') as file:
                file.write(output)
    except HTTPError as exc:
        print(f'Task check failed: HTTP {exc.code}', file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f'Task check failed: {exc}', file=sys.stderr)
        return 1
    if report['comparison'] == 'changed' or report['applicationWindow'] in ('not_open', 'cutoff_reached'):
        return 3
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
