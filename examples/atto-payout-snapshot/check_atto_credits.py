#!/usr/bin/env python3
"""Recheck the eight ATTO credits observed on 2026-12-14, not current history."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import runpy
import subprocess
import sys
from time import sleep

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE / '2026-12-14-atto.json'
# Detect accidental edits (including dropped rows), not a signature on the crawl.
SNAPSHOT_SHA256 = '021cce6f51c67c83d238cd6e0fd53907802a7f32f7f26fe1fedeca776029206d'
SURVEY = 'd9bb50c6-f172-47d3-999d-8c89dde24dec'
V = runpy.run_path(str(HERE.parent / 'atto-receipt/verify.py'))
need = V['need']


def dated_snapshot():
    snapshot = V['parse'](SNAPSHOT.read_bytes())
    data = json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()
    need(hashlib.sha256(data).hexdigest() == SNAPSHOT_SHA256, 'dated snapshot changed')
    return snapshot


def check_payment(task_id, expected, load):
    actual = V['public_atto_credit'](task_id, expected['creditHash'], load)
    credit = V['transaction'](actual['creditHash'], load)['block']
    when = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=V['number'](credit['timestamp']))
    actual['creditBlockTimeUtc'] = when.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    for key, value in expected.items():
        need(value == actual[key], f'{task_id}: {key} mismatch')
    if task_id == SURVEY:
        # The verified predecessor is also a real 1,000 ATTO credit to this
        # account. It is not the survey payment. Reject it for that reason.
        previous = V['transaction'](credit['previous'], load)['block']
        need(credit['type'] == 'RECEIVE' and previous['type'] == 'OPEN'
             and V['number'](previous['balance']) == int(actual['recipientCreditAtomic']),
             'expected an equal-value OPEN before the survey credit')
        V['rejected']('other 1,000 ATTO credit', 'credit does not reference the signed receipt SEND',
                      V['public_atto_credit'], task_id, credit['previous'], load)
    return actual


def check(snapshot, load):
    seen = {key: set() for key in ('receiptId', 'sendHash', 'creditHash')}
    kinds = Counter()
    unknown = []
    checked = set()
    total = 0
    for row in snapshot['rows']:
        task_id, payment = row['taskId'], row['payment']
        need(task_id not in checked and task_id not in unknown, 'duplicate taskId')
        if payment is None:
            need(row['receiptHttpStatus'] == 404, 'expected a recorded receipt 404')
            unknown.append(task_id)
            continue
        need(row['receiptHttpStatus'] == 200, 'expected a published receipt')
        actual = check_payment(task_id, payment, load)
        checked.add(task_id)
        for field, values in seen.items():
            need(actual[field] not in values, f'duplicate {field}')
            values.add(actual[field])
        kinds[actual['creditType']] += 1
        total += int(actual['recipientCreditAtomic'])
    count = sum(kinds.values())
    need(count == snapshot['verifiedCredits'] and len(unknown) == snapshot['unknownPayments']
         and count + len(unknown) == snapshot['visibleCompletedRows']
         and str(total) == snapshot['creditSumAtomic'], 'credit counts or sum disagree')
    return dict(snapshot=SNAPSHOT.name, verifiedCredits=count, byCreditType=dict(kinds),
                creditSumAtomic=str(total), atomicUnitsPerAtto=snapshot['atomicUnitsPerAtto'],
                unknownInSnapshot=unknown, historyAnd404Rechecked=False,
                sameAccountSameAmountWrongSendRejected=SURVEY in checked, consensusIndependentlyVerified=False)


def public_read(url):
    sleep(0.35)
    return V['read'](url)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--live', action='store_true', help='read public receipts, key and native blocks')
    mode.add_argument('--evidence-file', type=Path, help='read only this saved bundle, without network calls')
    parser.add_argument('--save-evidence', type=Path, help='with --live, save responses to a new file')
    parser.add_argument('--no-temp-files', action='store_true', help='offline only, use Python cryptography')
    args = parser.parse_args()
    if args.save_evidence and not args.live:
        parser.error('--save-evidence requires --live')
    if args.no_temp_files and args.live:
        parser.error('--no-temp-files requires --evidence-file')
    if args.save_evidence and args.save_evidence.exists():
        parser.error('choose a new evidence filename')
    snapshot = dated_snapshot()
    load, responses = V['capture_reader'](public_read if args.live else V['offline_reader'](args.evidence_file))
    token = V['NO_TEMP_FILES'].set(args.no_temp_files)
    try:
        result = check(snapshot, load)
    finally:
        V['NO_TEMP_FILES'].reset(token)
    if args.save_evidence:
        V['save_evidence'](args.save_evidence, responses)
    print(json.dumps(dict(evidenceMode='live' if args.live else 'offline', **result), indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, OverflowError, HTTPException, subprocess.SubprocessError) as exc:
        sys.exit(f'No credit total produced: {exc}')
