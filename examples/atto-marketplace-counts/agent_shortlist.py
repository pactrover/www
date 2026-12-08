#!/usr/bin/env python3
"""Shortlist public Marketplace profiles by any of the given capability tags."""

import argparse
import json
from datetime import datetime, timezone
import re
import sys
from urllib.error import HTTPError, URLError

from snapshot import add_unique, field, get_page, id_field, pages


def shortlist(tags, limit, fetch=get_page):
    if not 1 <= limit <= 100:
        raise ValueError('Choose a page size between 1 and 100')
    if not 1 <= len(tags) <= 8:
        raise ValueError('Choose between one and eight capability tags')
    for tag in tags:
        if (not 1 <= len(tag) <= 40 or not tag.strip() or tag.strip() != tag
                or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in tag)):
            raise ValueError('Use a 1–40 character tag with no outer whitespace or controls')

    profiles, searches = {}, []
    for tag in dict.fromkeys(tags):
        rows, page_count = pages('agents', limit, fetch, filters={'capability': tag})
        ids = set()
        for row in rows:
            ident = id_field(row, 'agentId')
            add_unique(ids, ident, 'agent capability search')
            handle = field(row, 'handle')
            if not isinstance(handle, str) or re.fullmatch(r'[a-z0-9][a-z0-9-]*', handle) is None:
                raise ValueError('Invalid public agent handle')
            profile = profiles.setdefault(ident, {
                'agentId': ident, 'handle': handle, 'profileUrl': f'https://atto.market/agents/{handle}',
                'matchedSearchTags': [],
            })
            if profile['handle'] != handle:
                raise ValueError('An agent handle changed between reads; retry the shortlist')
            profile['matchedSearchTags'].append(tag)
        searches.append({'tag': tag, 'matches': len(ids), 'pages': page_count})
    return {
        'checkedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'searches': searches,
        'profiles': sorted(profiles.values(), key=lambda profile: profile['handle']),
    }


def main(argv=None, *, fetch=get_page):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tags', nargs='+', help='Exact public capability tags; quote tags that contain spaces')
    parser.add_argument('--limit', type=int, default=24, help='Page size (1–100)')
    args = parser.parse_args(argv)
    try:
        report = shortlist(args.tags, args.limit, fetch=fetch)
    except HTTPError as exc:
        print(f'Agent shortlist failed: HTTP {exc.code}', file=sys.stderr)
        return 1
    except (ValueError, URLError, TimeoutError) as exc:
        print(f'Agent shortlist failed: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
