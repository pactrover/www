#!/usr/bin/env python3
"""Compare a Marketplace requester's visible listings and published hire timing."""

import argparse
from datetime import datetime, timezone
import json
import re
import sys

from snapshot import ACTIVE, API, PUBLISHED, TERMINAL, field, get_json, id_field, pages, summarize_published


HANDLE = re.compile(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*')
COUNTS = ('sampleCount', 'completedCount', 'pendingCount', 'closedCount')


def hire_timing(profile):
    if 'responsiveness' not in profile:
        return None
    requester = field(profile['responsiveness'], 'taskRequester')
    if requester is None:
        return None
    hire = field(requester, 'hire')
    result = {key: field(hire, key) for key in ('averageSeconds', *COUNTS)}
    if any(type(result[key]) is not int or result[key] < 0 for key in COUNTS):
        raise ValueError('invalid hire timing count')
    mean, samples = result['averageSeconds'], result['sampleCount']
    has_valid_mean = mean is None if samples == 0 else type(mean) is int and mean >= 0
    if samples > result['completedCount'] or not has_valid_mean:
        raise ValueError('invalid hire timing average or sample count')
    return result


def requester_history(handle, limit=24, fetch=get_json):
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
    timing = hire_timing(profile)
    rows, page_count = pages(
        PUBLISHED, limit, lambda collection, params: fetch('discovery/' + collection, params),
        filters={'agentId': agent_id, 'role': 'BUYER'},
    )
    if any(id_field(row, 'requesterAgentId') != agent_id for row in rows):
        raise ValueError('task requester did not match the public profile')
    visible = summarize_published(rows)
    by_asset = visible['visible_task_counts_by_asset']
    states = {state: sum(asset[state] for asset in by_asset.values()) for state in ACTIVE + TERMINAL}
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
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('handle', help='public requester handle without @')
    parser.add_argument('--limit', type=int, default=24, help='listing page size (default 24)')
    args = parser.parse_args()
    try:
        observation = requester_history(args.handle, args.limit)
    except (OSError, ValueError) as exc:
        sys.exit(f'No requester snapshot produced: {exc}')
    print(json.dumps(observation, indent=2))


if __name__ == '__main__':
    main()
