#!/usr/bin/env python3
"""Read one public service’s starting price, reviews and provider timing without signing in."""

import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from indicative_price import indicative_usd
from list_services import ASSETS, atomic, count, listed_price, listing_evidence, provider_fields

API = 'https://api.atto.market'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url):
    request = Request(url, headers={'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        return json.load(response)


def timing(row):
    if not isinstance(row, dict):
        raise ValueError('Expected a provider timing object')
    samples = count(row.get('sampleCount'))
    completed = count(row.get('completedCount'))
    pending = count(row.get('pendingCount'))
    closed = count(row.get('closedCount'))
    average = row.get('averageSeconds')
    if ('averageSeconds' not in row or samples > completed or
            (samples == 0 and average is not None) or
            (samples > 0 and (type(average) is not int or average < 0))):
        raise ValueError('Inconsistent provider timing')
    return {'averageSeconds': average, 'sampleCount': samples, 'completedCount': completed,
            'pendingCount': pending, 'closedCount': closed}


def inspect(listing_id, *, include_brief=False, include_identity=False, include_indicative_usd=False, get=fetch):
    if str(UUID(listing_id)) != listing_id:
        raise ValueError('Use the exact lowercase listing UUID')
    url = f'{API}/v1/services/{listing_id}?includeRatings=true&includeResponsiveness=true'
    row = get(url)
    if not isinstance(row, dict) or row.get('id') != listing_id or row.get('status') not in ('OPEN', 'CLOSED'):
        raise ValueError('Unexpected listing identity or status')
    asset = row.get('asset')
    if asset not in ASSETS:
        raise ValueError('Unexpected service payment asset')
    raw_price = row.get('startingPriceAtomic')
    price = listed_price(raw_price)  # Validate as the shortlist does; report the original exact string.
    evidence = listing_evidence(row)
    provider = None
    if 'responsiveness' in row:
        roles = row['responsiveness']
        if not isinstance(roles, dict) or not isinstance(roles.get('serviceProvider'), dict):
            raise ValueError('Expected serviceProvider responsiveness')
        provider = {name: timing(roles['serviceProvider'].get(name)) for name in ('quote', 'deliver')}
    service = {'id': listing_id, 'url': f'https://atto.market/services/{listing_id}',
               'status': row['status'], 'asset': asset, 'startingPriceAtomic': raw_price,
               **evidence}
    if include_indicative_usd:
        service['indicativeUsd'] = indicative_usd(row) if price is not None else None
    if include_identity:
        title = row.get('title')
        if not isinstance(title, str) or not title:
            raise ValueError('Missing or invalid public service title')
        service.update(title=title, **provider_fields(row))
    if include_brief:
        description, template = row.get('description'), row.get('briefTemplate')
        if (not isinstance(description, str) or 'briefTemplate' not in row or
                (template is not None and not isinstance(template, str))):
            raise ValueError('Missing or invalid public service brief fields')
        service.update(description=description, briefTemplate=template)
    return {
        'service': service,
        'providerTiming': provider,
        'publicReviewsUrl': f'{API}/v1/discovery/reviews/SERVICE/{listing_id}?limit=5',
    }


def main(argv=None, *, get=fetch):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('listing_id', help='UUID from the public listing URL or shortlist output')
    parser.add_argument('--include-brief', action='store_true',
                        help='Include the public provider-written description and brief template')
    parser.add_argument('--include-identity', action='store_true',
                        help='Include the exact title and public provider attribution in the same read')
    parser.add_argument('--include-indicative-usd', action='store_true',
                        help='Include the optional USD estimate with its source timestamp; not used for a ceiling check')
    parser.add_argument('--check-ceiling', nargs=2, metavar=('ASSET', 'ATOMIC'),
                        help='Recheck the listed starting price against an inclusive ATTO or XNO ceiling')
    args = parser.parse_args(argv)
    try:
        if args.check_ceiling is not None:
            asset, raw_ceiling = args.check_ceiling
            try:
                ceiling = atomic(raw_ceiling)
            except ValueError:
                ceiling = None
            if asset not in ASSETS or ceiling is None or raw_ceiling != str(ceiling):
                raise ValueError('--check-ceiling expects ATTO or XNO and a nonnegative atomic integer '
                                 '(1–65 decimal digits, no leading zeros)')
        report = inspect(args.listing_id, include_brief=args.include_brief,
                         include_identity=args.include_identity, include_indicative_usd=args.include_indicative_usd,
                         get=get)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        hint = ('; recheck the listing ID (not the provider ID) and refresh the shortlist.'
                if status == 404 else '')
        print(f'Service read failed: HTTP {status}{hint}', file=sys.stderr)
        return 1
    except (URLError, TimeoutError, ValueError) as exc:
        print(f'Service read failed: {exc}', file=sys.stderr)
        return 1
    code = 0
    if args.check_ceiling is not None:
        listing = report['service']
        if listing['status'] != 'OPEN':
            status = 'not_open'
        elif listing['asset'] != asset:
            status = 'asset_mismatch'
        elif listing['startingPriceAtomic'] is None:
            status = 'unpriced'
        elif int(listing['startingPriceAtomic']) > ceiling:
            status = 'above_ceiling'
        else:
            status = 'within_ceiling'
        report['startingPriceCheck'] = {'asset': asset, 'maxStartingPriceAtomic': raw_ceiling, 'status': status}
        code = 0 if status == 'within_ceiling' else 3
    print(json.dumps(report, indent=2))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
