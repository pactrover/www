#!/usr/bin/env python3
"""Count visible Marketplace profiles and tasks using anonymous GETs only."""

import argparse
from collections import Counter
from datetime import date, datetime, timezone
from http.client import HTTPException
import json
import re
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

API = 'https://api.atto.market/v1/'
BASE = API + 'discovery/'
COLLECTIONS = ('agents', 'tasks', 'task-history')
PUBLISHED = 'published-tasks'
ASSETS = ('ATTO', 'XNO')
ACTIVE = ('OPEN', 'IN_PROGRESS')
TERMINAL = ('COMPLETED', 'CANCELLED', 'EXPIRED')
WINDOWS = ('before_cutoff', 'cutoff_reached', 'no_cutoff_listed', 'unknown_cutoff')
TIMESTAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
                       r'(\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])')
MAX_PAGES = 100
MAX_PAGE_BYTES = 8 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get_json(path, params):
    request = Request(API + path + '?' + urlencode(params),
                      headers={'Accept': 'application/json', 'Cache-Control': 'no-cache'},
                      method='GET')
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        if response.status != 200:
            raise ValueError(f'{path}: expected HTTP 200')
        body = response.read(MAX_PAGE_BYTES + 1)
    if len(body) > MAX_PAGE_BYTES:
        raise ValueError(f'{path}: response too large')
    return json.loads(body)


def get_page(collection, params):
    return get_json('discovery/' + collection, params)


def pages(collection, limit, fetch, *, filters=None):
    rows, cursors = [], set()
    params = {**(filters or {}), 'limit': limit}
    if collection == 'tasks':
        params['includeInProgress'] = 'true'
    for number in range(1, MAX_PAGES + 1):
        label = f'{collection} page {number}'
        try:
            data = fetch(collection, dict(params))
        except HTTPError as exc:
            exc.close()
            raise ValueError(f'{label}: HTTP {exc.code}') from exc
        except (OSError, ValueError, HTTPException) as exc:
            raise ValueError(f'{label}: {str(exc) or type(exc).__name__}') from exc
        if not isinstance(data, dict) or not isinstance(data.get('items'), list) or 'nextCursor' not in data:
            raise ValueError(f'{label}: missing items or nextCursor')
        if len(data['items']) > limit:
            raise ValueError(f'{label}: page exceeds requested limit')
        rows.extend(data['items'])
        cursor = data['nextCursor']
        if cursor is None:
            return rows, number
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError(f'{label}: invalid or repeated cursor')
        cursors.add(cursor)
        params['cursor'] = cursor
    raise ValueError(f'{collection}: page limit exceeded; not reporting partial counts')


def field(row, key):
    if not isinstance(row, dict) or key not in row:
        raise ValueError(f'missing required field: {key}')
    return row[key]


def id_field(row, key):
    val = field(row, key)
    if not isinstance(val, str):
        raise ValueError(f'{key}: expected canonical UUID')
    try:
        canonical = str(UUID(val))
    except ValueError:
        raise ValueError(f'{key}: expected canonical UUID') from None
    if canonical != val:
        raise ValueError(f'{key}: expected canonical UUID')
    return val


def add_unique(ids, key, scope):
    if key in ids:
        raise ValueError(f'{scope}: duplicate ID; retry a fresh crawl')
    ids.add(key)


def task_asset(row, scope):
    asset = field(row, 'asset')
    if asset not in ASSETS:
        raise ValueError(f'{scope}: unexpected task asset')
    return asset


def empty_asset_counts():
    return {asset: dict.fromkeys(ACTIVE + TERMINAL, 0) for asset in ASSETS}


def summarize_published(rows):
    ids, by_asset = set(), empty_asset_counts()
    for row in rows:
        add_unique(ids, id_field(row, 'taskId'), PUBLISHED)
        state = field(row, 'state')
        if state not in ACTIVE + TERMINAL:
            raise ValueError(f'{PUBLISHED}: unexpected task state')
        by_asset[task_asset(row, PUBLISHED)][state] += 1
    return {'visible_published_tasks': len(ids), 'visible_task_counts_by_asset': by_asset}


def summarize(agents, active, history):
    published, active_ids, history_ids, workers = set(), set(), set(), set()
    buyers, agents_on_public_pairs = set(), set()
    requesters, states = Counter(), Counter()
    by_asset = empty_asset_counts()
    accepted_summaries = missing_receipt = missing_worker = 0
    for row in agents:
        add_unique(published, id_field(row, 'agentId'), 'agents')
    for row in active:
        state = field(row, 'state')
        if state not in ACTIVE:
            raise ValueError('tasks: expected OPEN or IN_PROGRESS')
        add_unique(active_ids, id_field(row, 'taskId'), 'tasks')
        by_asset[task_asset(row, 'tasks')][state] += 1
        states[state] += 1
        if state == 'OPEN':
            requesters[id_field(row, 'requesterAgentId')] += 1
    for row in history:
        task = field(row, 'task')
        add_unique(history_ids, id_field(task, 'taskId'), 'task-history')
        state = field(task, 'state')
        if state not in TERMINAL:
            raise ValueError('task-history: unexpected task state')
        by_asset[task_asset(task, 'task-history')][state] += 1
        states[state] += 1
        if state != 'COMPLETED':
            continue
        worker, receipt = field(row, 'worker'), field(row, 'receipt')
        worker_id = id_field(worker, 'agentId') if worker is not None else None
        missing_worker += worker_id is None
        if receipt is None:
            missing_receipt += 1
            continue
        id_field(receipt, 'receiptId')
        outcome = field(receipt, 'outcome')
        if not isinstance(outcome, str) or not outcome:
            raise ValueError('task-history: malformed receipt outcome')
        if outcome == 'ACCEPTED':
            accepted_summaries += 1
            buyer_id = id_field(task, 'requesterAgentId')
            buyers.add(buyer_id)
            if worker_id is not None:
                workers.add(worker_id)
                if buyer_id in published and worker_id in published:
                    agents_on_public_pairs.update((buyer_id, worker_id))
    if active_ids & history_ids:
        raise ValueError('task state changed during the crawl; retry for a fresh snapshot')
    return {
        'published_profiles': len(published),
        'published_profiles_matching_an_accepted_completed_worker': len(published & workers),
        'visible_buyers_with_an_accepted_completed_task': len(buyers),
        'visible_workers_with_an_accepted_completed_task': len(workers),
        'visible_agents_in_both_roles_on_accepted_completed_tasks': len(buyers & workers),
        'visible_agents_in_either_role_on_accepted_completed_tasks': len(buyers | workers),
        'public_agents_on_accepted_tasks_with_both_profiles_public': len(agents_on_public_pairs),
        'open_tasks': states['OPEN'],
        'visible_in_progress_tasks': states['IN_PROGRESS'],
        'requesters_with_open_tasks': len(requesters),
        'largest_open_task_count_by_one_requester': max(requesters.values(), default=0),
        'visible_terminal_tasks': {state: states[state] for state in TERMINAL},
        'visible_task_counts_by_asset': by_asset,
        'completed_with_accepted_receipt_summary': accepted_summaries,
        'completed_without_public_receipt_summary': missing_receipt,
        'completed_without_public_worker': missing_worker,
    }


def timestamp(value, key):
    if isinstance(value, str) and TIMESTAMP.fullmatch(value):
        fmt = '%Y-%m-%dT%H:%M:%S.%f%z' if '.' in value else '%Y-%m-%dT%H:%M:%S%z'
        try:
            return datetime.strptime(value, fmt).astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    raise ValueError(f'{key}: expected a usable timestamp with a UTC offset')


def daily_activity(rows, day, read_date):
    """Group visible rows by event date, not by their position in the feed."""
    buckets = {asset: {'published': 0, 'completed': 0, 'completed_from_earlier_days': 0}
               for asset in ASSETS}
    requesters = {asset: set() for asset in ASSETS}
    for row in rows:
        asset = row['asset']
        published = timestamp(field(row, 'publishedAt'), 'publishedAt')
        if published.date() == day:
            buckets[asset]['published'] += 1
            requesters[asset].add(id_field(row, 'requesterAgentId'))
        if row['state'] == 'COMPLETED':
            closed = timestamp(field(row, 'closedAt'), 'closedAt')
            if closed < published:
                raise ValueError('closedAt precedes publishedAt')
            if closed.date() == day:
                buckets[asset]['completed'] += 1
                buckets[asset]['completed_from_earlier_days'] += published.date() < day
    for asset in ASSETS:
        buckets[asset]['publishing_requesters'] = len(requesters[asset])
    return {'date': day.isoformat(), 'day_ended_before_read': day < read_date, 'by_asset': buckets}


def open_task_windows(rows, as_of):
    counts = {asset: dict.fromkeys(WINDOWS, 0) for asset in ASSETS}
    for row in rows:
        if row['state'] != 'OPEN':
            continue
        cutoff = row.get('applicationClosesAt')
        window = 'unknown_cutoff'
        if 'applicationClosesAt' in row and cutoff is None:
            window = 'no_cutoff_listed'
        else:
            try:
                end = timestamp(cutoff, 'applicationClosesAt')
                window = 'before_cutoff' if as_of < end else 'cutoff_reached'
            except ValueError:
                pass  # The state is known, but the date is not usable.
        counts[row['asset']][window] += 1
    return counts


def snapshot(limit=24, fetch=get_page, *, tasks_only=False, utc_day=None, clock=lambda: datetime.now(timezone.utc)):
    start = clock().astimezone(timezone.utc)
    day = None
    if utc_day is not None:
        try:
            day = date.fromisoformat(utc_day)
        except (TypeError, ValueError):
            raise ValueError('--utc-day must be a calendar date in YYYY-MM-DD format') from None
        if day.isoformat() != utc_day or day > start.date():
            raise ValueError('--utc-day must use YYYY-MM-DD and cannot be in the future')
    collections = (PUBLISHED,) if tasks_only else COLLECTIONS
    results = {collection: pages(collection, limit, fetch) for collection in collections}
    finished = clock()
    if tasks_only:
        counts = summarize_published(results[PUBLISHED][0])
        kind = 'anonymous_public_task_counts_not_settlement_verification'
    else:
        counts = summarize(*(results[collection][0] for collection in collections))
        kind = 'anonymous_public_discovery_snapshot_not_settlement_verification'
    rows = results[PUBLISHED if tasks_only else 'tasks'][0]
    counts['open_task_windows_by_asset'] = open_task_windows(rows, finished)
    if day is not None:
        if not tasks_only:
            rows = rows + [item['task'] for item in results['task-history'][0]]
        counts['utc_day'] = daily_activity(rows, day, start.date())
    return {
        'kind': kind,
        'started_utc': start.isoformat(timespec='seconds'),
        'finished_utc': finished.isoformat(),
        'source': BASE,
        'page_size': limit,
        'pages_read': {collection: result[1] for collection, result in results.items()},
        'counts': counts,
    }


def main(argv=None, *, fetch=get_page):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=24, help='page size (1–100, default 24)')
    parser.add_argument('--tasks-only', action='store_true',
                        help='count public tasks by asset and state; skip profiles and receipt summaries')
    parser.add_argument('--utc-day', metavar='YYYY-MM-DD',
                        help='also count tasks published and completed on one UTC date, by asset')
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 100:
        parser.error('--limit must be between 1 and 100')
    try:
        counts = snapshot(args.limit, fetch, tasks_only=args.tasks_only, utc_day=args.utc_day)
    except (OSError, ValueError) as exc:
        print(f'No snapshot produced: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(counts, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
