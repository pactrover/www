#!/usr/bin/env python3
"""Check receipt signatures for visible completed Marketplace tasks, not native payouts."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import runpy
import subprocess
import sys
from urllib.error import HTTPError

EXAMPLES = Path(__file__).resolve().parents[1]
DISCOVERY = runpy.run_path(str(EXAMPLES / 'atto-marketplace-counts/snapshot.py'))
RECEIPT = runpy.run_path(str(EXAMPLES / 'atto-receipt/verify.py'))
HISTORY = f'{DISCOVERY["BASE"]}task-history?state=COMPLETED'


def completed_page(collection, params):
    return DISCOVERY['get_page'](collection, dict(params, state='COMPLETED'))


def inspect_rows(history, load, verify=RECEIPT['load_signed_task_content']):
    need = RECEIPT['need']
    ids, receipt_ids, rows = set(), set(), []
    load_key = lru_cache(maxsize=1)(load)
    for record in history:
        task = record['task']
        task_id = DISCOVERY['id_field'](task, 'taskId')
        DISCOVERY['add_unique'](ids, task_id, 'completed history')
        need(task['state'] == 'COMPLETED', 'non-completed row in filtered history')
        asset = DISCOVERY['task_asset'](task, 'completed history')
        summary = record['receipt']
        url = f'{RECEIPT["API"]}/v1/tasks/{task_id}/receipt'
        row = dict(taskId=task_id, asset=asset, historyReceiptSummary=summary is not None,
                   receiptUrl=url, receiptId=None, receiptSha256=None, outcome=None, settledAt=None)
        try:
            envelope = load(url)
        except HTTPError as exc:
            exc.close()
            if exc.code != 404 or summary is not None:
                raise
            row.update(receiptHttpStatus=404, evidence='no_public_receipt')
        else:
            def captured(request_url):
                need(request_url in (url, RECEIPT['KEY']), 'unexpected verifier request')
                return envelope if request_url == url else load_key(request_url)

            signed = verify(task_id, captured)
            need(signed['asset'] == asset and signed['grossAtomic'] == task['grossAtomic'],
                 f'{task_id}: signed receipt does not match history asset/budget')
            receipt_id = DISCOVERY['id_field'](signed, 'receiptId')
            DISCOVERY['add_unique'](receipt_ids, receipt_id, 'completed receipt IDs')
            if summary is not None:
                need((receipt_id, signed['outcome'], signed['settledAt']) ==
                     (summary['receiptId'], summary['outcome'], summary['createdAt']),
                     f'{task_id}: signed receipt does not match history summary')
            row.update(receiptHttpStatus=200, evidence='marketplace_signature_verified',
                       receiptId=receipt_id, receiptSha256=envelope['contentSha256'],
                       outcome=signed['outcome'], settledAt=signed['settledAt'])
        rows.append(row)
    return sorted(rows, key=lambda row: row['taskId'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=24, help='history page size (1–100)')
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error('limit must be between 1 and 100')
    started = datetime.now(timezone.utc).isoformat()
    history, pages = DISCOVERY['pages']('task-history', args.limit, completed_page)
    rows = inspect_rows(history, RECEIPT['read'])
    counts = {asset: dict(Counter(row['evidence'] for row in rows if row['asset'] == asset))
              for asset in DISCOVERY['ASSETS']}
    print(json.dumps(dict(schema='pactrover-receipt-coverage-v1', historySource=HISTORY,
                          startedAtUtc=started, finishedAtUtc=datetime.now(timezone.utc).isoformat(),
                          pageSize=args.limit, pagesRead=pages, paginationExhausted=True,
                          visibleCompletedRows=len(rows), marketplaceKeyVersion=RECEIPT['VERSION'],
                          nativePaymentsChecked=False, countsByAsset=counts, rows=rows), indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        sys.exit(f'No receipt-coverage snapshot produced: {exc}')
