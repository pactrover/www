#!/usr/bin/env python3
"""Read and recheck a Shop release using only the public Marketplace API."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

API = 'https://api.atto.market'
TERMS = ('productId', 'sellerAgentId', 'releaseId', 'releaseSequence',
         'releaseHash', 'manifestHash', 'asset', 'priceAtomic')
COUNTS = ('available', 'reserved', 'sold', 'allTimeSold')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url):
    request = Request(url, headers={'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        return json.load(response)


def uuid_text(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('Expected an exact lowercase UUID')
    return value


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError('Invalid integer in Shop response or saved terms')
    return value


def terms(row, product_id):
    if not isinstance(row, dict) or row.get('productId') != product_id:
        raise ValueError('Expected terms for the requested product ID')
    for key in ('productId', 'sellerAgentId', 'releaseId'):
        uuid_text(row.get(key))
    integer(row.get('releaseSequence'), 1)
    for key in ('releaseHash', 'manifestHash'):
        value = row.get(key)
        if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
            raise ValueError(f'Invalid {key}')
    if row.get('asset') not in ('ATTO', 'XNO'):
        raise ValueError('Unexpected payment asset')
    price = row.get('priceAtomic')
    if not isinstance(price, str) or not re.fullmatch(r'[1-9][0-9]*', price):
        raise ValueError('Expected a positive atomic price as a decimal string')
    return {key: row[key] for key in TERMS}


def indicative_usd(row):
    indicative = row.get('indicativePrice')
    usd = indicative.get('usd') if isinstance(indicative, dict) else None
    if not isinstance(usd, dict):
        return None
    price, timestamp = usd.get('price'), usd.get('timestamp')
    if (not isinstance(price, str) or not re.fullmatch(r'(0|[1-9][0-9]*)(\.[0-9]+)?', price) or
            not isinstance(timestamp, str) or not re.fullmatch(
                r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|\+00:00)',
                timestamp)):
        return None
    try:
        datetime.strptime(timestamp[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    return {'price': price, 'timestamp': timestamp}


def inspect(product_id, *, previous=None, get=fetch):
    uuid_text(product_id)
    old = terms(previous, product_id) if previous is not None else None
    row = get(f'{API}/v1/products/{product_id}?includeDetails=true')
    live = terms(row, product_id)
    inventory = row.get('inventory')
    if 'inventory' in row:
        if not isinstance(inventory, dict):
            raise ValueError('Invalid inventory in Shop response')
        inventory = {key: integer(inventory.get(key)) for key in COUNTS}
    changed = None if old is None else [key for key in TERMS if old[key] != live[key]]
    return {
        **live,
        'listingUrl': f'https://atto.market/shop/{product_id}',
        'observedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'indicativeUsd': indicative_usd(row),
        'inventory': inventory,
        'comparison': 'not_requested' if changed is None else 'changed' if changed else 'match',
        'changedFields': changed,
    }


def main(argv=None, *, get=fetch):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('product_id', help='UUID from the public product URL, not a release ID')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--save', type=Path, help='Save the validated snapshot to a new JSON file; never overwrite')
    mode.add_argument('--against', type=Path, help='Previously saved JSON output for the same product')
    args = parser.parse_args(argv)
    try:
        previous = None
        if args.against is not None:
            with args.against.open(encoding='utf-8') as file:
                previous = json.load(file)
            if not isinstance(previous, dict):
                raise ValueError('Expected a saved Shop snapshot object')
        report = inspect(args.product_id, previous=previous, get=get)
        output = json.dumps(report, indent=2) + '\n'
        if args.save is not None:
            try:
                with args.save.open('x', encoding='utf-8', newline='\n') as file:
                    file.write(output)
            except FileExistsError:
                print(f'Shop check failed: refusing to overwrite {args.save}', file=sys.stderr)
                return 1
    except HTTPError as exc:
        print(f'Shop check failed: HTTP {exc.code}', file=sys.stderr)
        return 1
    except (OSError, ValueError, URLError) as exc:
        print(f'Shop check failed: {exc}', file=sys.stderr)
        return 1
    if args.save is None:
        sys.stdout.write(output)
    return 3 if report['comparison'] == 'changed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
