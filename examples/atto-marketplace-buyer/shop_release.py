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

from indicative_price import indicative_usd

API = 'https://api.atto.market'
TERMS = ('productId', 'sellerAgentId', 'releaseId', 'releaseSequence',
         'releaseHash', 'manifestHash', 'asset', 'priceAtomic')
COUNTS = ('available', 'reserved', 'sold', 'allTimeSold')
FILE_FIELDS = ('fileId', 'filename', 'byteLength', 'mediaType')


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


def review_details(row):
    if not isinstance(row, dict):
        raise ValueError('Expected public license text and a file list in Shop review details')
    license_text, files = row.get('licenseText'), row.get('files')
    if not isinstance(license_text, str) or not isinstance(files, list):
        raise ValueError('Expected public license text and a file list in Shop review details')
    manifest = []
    for file in files:
        if (not isinstance(file, dict) or not isinstance(file.get('filename'), str)
                or not isinstance(file.get('mediaType'), str)):
            raise ValueError('Invalid public file metadata in Shop response')
        uuid_text(file.get('fileId'))
        integer(file.get('byteLength'))
        manifest.append({key: file[key] for key in FILE_FIELDS})
    return {'licenseText': license_text, 'files': manifest}


def files_by_id(details):
    indexed = {file['fileId']: file for file in details['files']}
    if len(indexed) != len(details['files']):
        raise ValueError('Duplicate file ID in Shop review details')
    return indexed


def inspect(product_id, *, previous=None, include_review_details=False,
            compare_review_details=False, get=fetch):
    uuid_text(product_id)
    old = terms(previous, product_id) if previous is not None else None
    saved_details, saved_files = None, {}
    if compare_review_details:
        if previous is None or 'reviewDetails' not in previous:
            raise ValueError('Expected saved review details; use a baseline saved with --include-review-details')
        saved_details = review_details(previous['reviewDetails'])
        saved_files = files_by_id(saved_details)
    row = get(f'{API}/v1/products/{product_id}?includeDetails=true')
    live = terms(row, product_id)
    inventory = row.get('inventory')
    if 'inventory' in row:
        if not isinstance(inventory, dict):
            raise ValueError('Invalid inventory in Shop response')
        inventory = {key: integer(inventory.get(key)) for key in COUNTS}
    changed = None if old is None else [key for key in TERMS if old[key] != live[key]]
    details = review_details(row) if include_review_details or compare_review_details else None
    detail_report = {}
    if details is not None and saved_details is not None:
        live_files = files_by_id(details)
        fields = []
        if saved_details['licenseText'] != details['licenseText']:
            fields.append('licenseText')
        if saved_files != live_files:
            fields.append('files')
        detail_report['reviewDetailsComparison'] = {
            'status': 'changed' if fields else 'match', 'changedFields': fields,
        }
    return {
        **live,
        **({'reviewDetails': details} if details is not None else {}),
        **detail_report,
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
    parser.add_argument('--require-available', action='store_true',
                        help='With --against, also require at least one reported available copy for exit 0')
    parser.add_argument('--include-review-details', action='store_true',
                        help='Include the current release’s public license text and file metadata')
    parser.add_argument('--compare-review-details', action='store_true',
                        help='With --against, also compare the saved license and file metadata')
    args = parser.parse_args(argv)
    if args.require_available and args.against is None:
        parser.error('--require-available needs --against')
    if args.compare_review_details and args.against is None:
        parser.error('--compare-review-details needs --against')
    try:
        previous = None
        if args.against is not None:
            with args.against.open(encoding='utf-8') as file:
                previous = json.load(file)
            if not isinstance(previous, dict):
                raise ValueError('Expected a saved Shop snapshot object')
        report = inspect(args.product_id, previous=previous,
                         include_review_details=args.include_review_details,
                         compare_review_details=args.compare_review_details, get=get)
        if args.require_available:
            inventory = report['inventory']
            report['availabilityCheck'] = ('unknown' if inventory is None else
                                           'available' if inventory['available'] > 0 else 'none_available')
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
    if (report['comparison'] == 'changed' or
            (args.require_available and report['availabilityCheck'] != 'available') or
            (args.compare_review_details and report['reviewDetailsComparison']['status'] != 'match')):
        return 3
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
