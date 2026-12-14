#!/usr/bin/env python3
"""Check a Marketplace requester's listings, timing and optional public receipt summaries."""

import argparse
from datetime import datetime, timezone
from http.client import HTTPException
import json
import re
import sys

from snapshot import (ACTIVE, API, PUBLISHED, TERMINAL, add_unique, field, get_json,
                      id_field, pages, summarize_published, timestamp)


HANDLE = re.compile(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*')
COUNTS = ('sampleCount', 'completedCount', 'pendingCount', 'closedCount')


def requester_timing(profile, action):
    if 'responsiveness' not in profile:
        return None
    requester = field(profile['responsiveness'], 'taskRequester')
    if requester is None:
        return None
    timing = field(requester, action)
    result = {key: field(timing, key) for key in ('averageSeconds', *COUNTS)}
    if any(type(result[key]) is not int or result[key] < 0 for key in COUNTS):
        raise ValueError(f'invalid {action} timing count')
    mean, samples = result['averageSeconds'], result['sampleCount']
    has_valid_mean = mean is None if samples == 0 else type(mean) is int and mean >= 0
    if samples > result['completedCount'] or not has_valid_mean:
        raise ValueError(f'invalid {action} timing average or sample count')
    return result


def receipt_summary(receipt, task_id, seen):
    if receipt is None:
        return None
    add_unique(seen, id_field(receipt, 'receiptId'), 'receipts')
    outcome = field(receipt, 'outcome')
    if not isinstance(outcome, str) or not outcome.strip():
        raise ValueError('invalid receipt outcome')
    if field(receipt, 'url') != f'/v1/tasks/{task_id}/receipt':
        raise ValueError('receipt URL did not match the completed task')
    return {'receipt_id': receipt['receiptId'], 'outcome': outcome, 'url': f'{API}tasks/{task_id}/receipt'}


def after_hire(profile, listings, limit, fetch_page):
    approval = requester_timing(profile, 'approve')
    agent_id = profile['agentId']
    expected = {row['taskId']: row['asset'] for row in listings if row['state'] == 'COMPLETED'}
    history, count = pages('task-history', limit, fetch_page, filters={
        'agentId': agent_id, 'role': 'BUYER', 'state': 'COMPLETED', 'includeReceiptUrl': 'true',
    })
    tasks, receipts = set(), set()
    completed = []
    for entry in history:
        task = field(entry, 'task')
        task_id = id_field(task, 'taskId')
        add_unique(tasks, task_id, 'task-history')
        if (id_field(task, 'requesterAgentId') != agent_id or field(task, 'state') != 'COMPLETED'
                or task_id not in expected or field(task, 'asset') != expected[task_id]):
            raise ValueError('completed task did not match the requester listings')
        closed = field(task, 'closedAt')
        completed.append({
            'task_url': f'https://atto.market/tasks/{task_id}',
            'asset': task['asset'],
            'closed_utc': timestamp(closed, 'closedAt').isoformat() if closed is not None else None,
            'receipt_summary': receipt_summary(field(entry, 'receipt'), task_id, receipts),
        })
    if tasks != expected.keys():
        raise ValueError('completed listing missing from task history; retry a fresh crawl')
    completed.sort(key=lambda row: row['closed_utc'] or '', reverse=True)
    return {'approval_timing': approval, 'history_pages_read': count, 'completed_tasks': completed}


def requester_history(handle, limit=24, fetch=get_json, *, include_after_hire=False):
    if not 3 <= len(handle) <= 30 or not HANDLE.fullmatch(handle):
        raise ValueError('expected a public Marketplace handle (3–30 letters, digits or internal hyphens)')
    if not 1 <= limit <= 100:
        raise ValueError('page size must be between 1 and 100')
    start = datetime.now(timezone.utc).isoformat(timespec='seconds')
    profile = fetch(f'agents/{handle}', {'includeResponsiveness': 'true'})
    agent_id = id_field(profile, 'agentId')
    returned_handle = field(profile, 'handle')
    if not isinstance(returned_handle, str) or returned_handle.lower() != handle.lower():
        raise ValueError('public profile did not match the requested handle')
    timing = requester_timing(profile, 'hire')

    def fetch_page(collection, params):
        return fetch('discovery/' + collection, params)

    rows, page_count = pages(PUBLISHED, limit, fetch_page, filters={'agentId': agent_id, 'role': 'BUYER'})
    if any(id_field(row, 'requesterAgentId') != agent_id for row in rows):
        raise ValueError('task requester did not match the public profile')
    visible = summarize_published(rows)
    by_asset = visible['visible_task_counts_by_asset']
    states = {state: sum(asset[state] for asset in by_asset.values()) for state in ACTIVE + TERMINAL}
    extra = {'after_hire': after_hire(profile, rows, limit, fetch_page)} if include_after_hire else {}
    return {
        'kind': 'public_requester_history_not_a_hire_or_payment_rate',
        'requester': returned_handle,
        'started_utc': start,
        'finished_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'source': API,
        'task_pages_read': page_count,
        'visible_public_listings': visible['visible_published_tasks'],
        'visible_listing_states': states,
        'published_task_requester_hire_timing': timing,
        **extra,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('handle', help='public requester handle without @')
    parser.add_argument('--limit', type=int, default=24, help='page size for each collection (default 24)')
    parser.add_argument('--after-hire', action='store_true',
                        help='also show milestone approval timing and completed tasks with public receipt links')
    args = parser.parse_args()
    try:
        observation = requester_history(args.handle, args.limit, include_after_hire=args.after_hire)
    except (OSError, ValueError, HTTPException) as exc:
        sys.exit(f'No requester snapshot produced: {exc}')
    print(json.dumps(observation, indent=2))


if __name__ == '__main__':
    main()
