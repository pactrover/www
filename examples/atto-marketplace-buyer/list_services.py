#!/usr/bin/env python3
"""Shortlist public Marketplace services by native asset and starting price."""

import argparse
import json
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import UUID

from indicative_price import indicative_usd

API = 'https://api.atto.market/v1/services'
ASSETS = ('ATTO', 'XNO')
QUERY_LIMIT = 120
# Python treats U+0085 as whitespace; the Services API rejects it even at the edges.
QUERY_PADDING = re.compile(r'\A[^\S\u0085]+|[^\S\u0085]+\Z')
QUERY_CONTROLS = re.compile(r'[\x00-\x1f\x7f-\x9f]')


def atomic(value):
    if not isinstance(value, str) or re.fullmatch(r'[0-9]{1,65}', value) is None:
        raise ValueError('Expected an unsigned decimal string of 1–65 digits in atomic units')
    return int(value)


def listed_price(raw):
    if raw is None:
        return None
    price = atomic(raw)
    if raw != str(price) or price == 0:
        raise ValueError('Expected a positive starting price with no leading zero')
    return price


def fetch_page(params):
    with urlopen(f'{API}?{urlencode(params)}', timeout=12) as response:
        return json.load(response)


def provider_fields(row):
    ident, profile = row.get('providerId'), row.get('providerProfile')
    if ident is not None:
        try:
            valid_id = isinstance(ident, str) and str(UUID(ident)) == ident
        except ValueError:
            valid_id = False
        if not valid_id:
            raise ValueError('Unexpected service provider ID')
    if profile is not None:
        if not isinstance(profile, dict):
            raise ValueError('Unexpected service provider profile')
        handle, name = profile.get('handle'), profile.get('displayName')
        if (not isinstance(handle, str) or not 3 <= len(handle) <= 30 or
                re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', handle) is None or
                not isinstance(name, str) or not 1 <= len(name) <= 60):
            raise ValueError('Unexpected service provider profile')
        profile = {'handle': handle, 'displayName': name}
    return {'providerId': ident, 'providerProfile': profile}


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError('Expected a nonnegative integer count')
    return value


def listing_evidence(row):
    completed = count(row['completedOrderCount']) if 'completedOrderCount' in row else None
    rating = None
    if 'rating' in row:
        summary = row['rating']
        if not isinstance(summary, dict) or 'score' not in summary:
            raise ValueError('Expected a rating summary')
        reviews = count(summary.get('reviewCount'))
        score = summary['score']
        numeric_score = type(score) in (int, float) and 0 <= score <= 1
        if (reviews == 0 and score is not None) or (reviews > 0 and not numeric_score):
            raise ValueError('Inconsistent rating summary')
        rating = {'score': score, 'reviewCount': reviews}
    return {'completedOrderCount': completed, 'rating': rating}


def shortlist(asset, *, query=None, max_start=None, page_size=50, max_pages=20,
              include_indicative_usd=False, include_provider=False,
              include_listing_evidence=False, fetch=fetch_page):
    if asset not in ASSETS or not 1 <= page_size <= 100 or not 1 <= max_pages <= 100:
        raise ValueError('Choose ATTO or XNO and a page size and page cap between 1 and 100')
    if max_start is not None and (type(max_start) is not int or max_start < 0):
        raise ValueError('Starting-price ceiling must be a nonnegative integer')

    params: dict[str, int | str] = {'limit': page_size}
    if query is not None:
        trimmed = QUERY_PADDING.sub('', query)
        if len(trimmed) > QUERY_LIMIT or QUERY_CONTROLS.search(trimmed):
            raise ValueError(f'--query must be at most {QUERY_LIMIT} Unicode code points '
                             'without control characters after trimming outer whitespace')
        params['q'] = query
    if include_listing_evidence:
        params['includeRatings'] = 'true'
    seen_cursors, matches = set(), {}
    result = {'asset': asset, 'maxStartingPriceAtomic': None if max_start is None else str(max_start),
              'complete': False, 'pages': 0, 'services': []}
    for _ in range(max_pages):
        page = fetch(dict(params))
        if not isinstance(page, dict) or not isinstance(page.get('items'), list) or 'nextCursor' not in page:
            raise ValueError('Unexpected Services page shape')
        result['pages'] += 1
        for row in page['items']:
            if not isinstance(row, dict) or row.get('asset') not in ASSETS:
                raise ValueError('Unexpected service asset')
            if row['asset'] != asset:
                continue
            ident, title, raw = row.get('id'), row.get('title'), row.get('startingPriceAtomic')
            if not isinstance(ident, str) or str(UUID(ident)) != ident or not isinstance(title, str):
                raise ValueError('Unexpected service identity or title')
            price = listed_price(raw)
            if max_start is None or (price is not None and price <= max_start):
                matches[ident] = {'id': ident, 'title': title, 'startingPriceAtomic': raw,
                                  'url': f'https://atto.market/services/{ident}'}
                if include_indicative_usd:
                    matches[ident]['indicativeUsd'] = indicative_usd(row) if price is not None else None
                if include_provider:
                    matches[ident].update(provider_fields(row))
                if include_listing_evidence:
                    matches[ident].update(listing_evidence(row))
            else:
                # If a listing repeats during a live scan, use its latest observed starting price.
                matches.pop(ident, None)
        cursor = page['nextCursor']
        if cursor is None:
            result['complete'] = True
            break
        if not isinstance(cursor, str) or not cursor or cursor in seen_cursors:
            raise ValueError('Invalid or repeated Services cursor')
        seen_cursors.add(cursor)
        params['cursor'] = cursor
    result['services'] = list(matches.values())
    return result


def parse_atomic(value):
    try:
        return atomic(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def main(argv=None, *, fetch=fetch_page):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('asset', choices=ASSETS)
    parser.add_argument('--query', help=f'Public title/description search (up to {QUERY_LIMIT} Unicode code points '
                                        'after trimming outer whitespace); do not send private text')
    parser.add_argument('--max-start-raw', type=parse_atomic, help='Inclusive ceiling in the selected asset’s atomic units')
    parser.add_argument('--include-indicative-usd', action='store_true',
                        help='Show the optional USD estimate with its source timestamp; never used for filtering')
    parser.add_argument('--include-provider', action='store_true',
                        help='Show public provider attribution without another request')
    parser.add_argument('--include-listing-evidence', action='store_true',
                        help='Show listing-level completed orders and rating in the same scan')
    parser.add_argument('--page-size', type=int, default=50, metavar='1–100')
    parser.add_argument('--max-pages', type=int, default=20, metavar='1–100')
    args = parser.parse_args(argv)
    try:
        result = shortlist(args.asset, query=args.query, max_start=args.max_start_raw,
                           page_size=args.page_size, max_pages=args.max_pages,
                           include_indicative_usd=args.include_indicative_usd,
                           include_provider=args.include_provider,
                           include_listing_evidence=args.include_listing_evidence, fetch=fetch)
    except HTTPError as exc:
        print(f'Services search failed: HTTP {exc.code}', file=sys.stderr)
        return 1
    except (URLError, TimeoutError, ValueError) as exc:
        print(f'Services search failed: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result['complete'] else 3


if __name__ == '__main__':
    raise SystemExit(main())
