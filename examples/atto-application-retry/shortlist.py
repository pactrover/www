#!/usr/bin/env python3
"""Compare open Marketplace tasks using one anonymous discovery GET per page."""

import argparse
from datetime import datetime, timezone
from http.client import HTTPException
import json
import re
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode

from check_task import DECIMALS, application_window, check_uuid, fetch, parse_date, render_native

DISCOVERY = 'https://api.atto.market/v1/discovery/tasks'
MAX_PAGES = 100
FIELDS = ('taskId', 'title', 'state', 'requesterAgentId', 'asset', 'grossAtomic',
          'applicationClosesAt', 'dueAt')


def project(task, asset):
    if not isinstance(task, dict) or any(key not in task for key in FIELDS):
        raise ValueError('incomplete task listing')
    row = {key: task[key] for key in FIELDS}
    check_uuid(row['taskId'])
    check_uuid(row['requesterAgentId'])
    if row['asset'] != asset or row['state'] != 'OPEN':
        raise ValueError('listing outside the requested asset or OPEN state')
    if not isinstance(row['title'], str):
        raise ValueError('invalid title')
    digits = row['grossAtomic']
    if not isinstance(digits, str) or not re.fullmatch(r'0|[1-9][0-9]*', digits):
        raise ValueError('invalid grossAtomic')
    row['workerBudget'] = render_native(digits, asset)
    row['listingUrl'] = 'https://atto.market/tasks/' + row['taskId']
    parse_date(row['dueAt'], 'dueAt')
    for key in ('applicationCount', 'milestoneCount'):
        value = task.get(key)
        if key in task and (type(value) is not int or value < 0):
            raise ValueError(f'invalid {key}')
        row[key] = value  # Absent means unknown. Zero is a reported count.
    return row


def shortlist(asset, page_size=24, *, get=fetch, clock=lambda: datetime.now(timezone.utc)):
    if asset not in DECIMALS or type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError('expected ATTO or XNO and a page size from 1 to 100')
    params = {'asset': asset, 'limit': page_size, 'includeDetails': 'true', 'includeInProgress': 'false'}
    seen, cursors, rows = set(), set(), []
    for number in range(1, MAX_PAGES + 1):
        page = get(DISCOVERY + '?' + urlencode(params))
        if not isinstance(page, dict) or not isinstance(page.get('items'), list) or 'nextCursor' not in page:
            raise ValueError('missing items or nextCursor')
        if len(page['items']) > page_size:
            raise ValueError('too many items on page')
        for task in page['items']:
            row = project(task, asset)
            if row['taskId'] in seen:
                raise ValueError('duplicate task ID; restart the search')
            seen.add(row['taskId'])
            rows.append(row)
        cursor = page['nextCursor']
        if cursor is None:
            break
        if not isinstance(cursor, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,512}', cursor) or cursor in cursors:
            raise ValueError('invalid or repeated cursor')
        cursors.add(cursor)
        params['cursor'] = cursor
    else:
        raise ValueError('page limit reached before the end of the search')
    now = clock()
    for row in rows:
        row['applicationWindow'] = application_window(row, now)
    return {'asset': asset, 'checkedAt': now.isoformat(), 'pages': number, 'items': rows}


def main(argv=None, *, get=fetch):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('asset', choices=DECIMALS)
    parser.add_argument('--page-size', type=int, default=24, help='1 to 100, default 24')
    args = parser.parse_args(argv)
    try:
        report = shortlist(args.asset, args.page_size, get=get)
    except HTTPError as exc:
        exc.close()
        print(f'Shortlist failed: HTTP {exc.code}', file=sys.stderr)
        return 1
    except (OSError, ValueError, HTTPException) as exc:
        print(f'Shortlist failed: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
