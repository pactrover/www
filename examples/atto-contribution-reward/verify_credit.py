#!/usr/bin/env python3
"""Check a public ATTO Send and its Open or Receive by hash or recipient height range."""

import argparse
import base64
import importlib.util
import json
from pathlib import Path
import subprocess
import sys


spec = importlib.util.spec_from_file_location(
    'native_atto_reward', Path(__file__).resolve().parents[1] / 'atto-receipt' / 'verify.py',
)
if spec is None or spec.loader is None:
    raise ImportError('cannot load the repository’s ATTO block checker')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


def recipient_key(address):
    prefix = 'atto://'
    message = 'expected a canonical V1 atto:// recipient address with a valid checksum'
    native.need(isinstance(address, str) and address.startswith(prefix)
                and len(address) == len(prefix) + 61, message)
    payload = base64.b32decode(address[len(prefix):].upper() + '===')
    key = payload[1:33]
    native.need(native.address(key) == address, message)
    return key


def verify_credit(send_hash, credit_hash, recipient, expected_atomic, *, heights=None,
                  load=native.read, open_history=native.credit_history):
    source = native.hex_bytes(send_hash, 32)
    native.need((credit_hash is None) != (heights is None), 'supply a credit hash or a height range, not both')
    if heights is None:
        native.hex_bytes(credit_hash, 32)
    else:
        window = native.credit_window(*heights)
    key = recipient_key(recipient)
    amount = native.number(expected_atomic)
    native.need(amount > 0, 'expected a positive atomic amount')

    def block(hash_):
        return native.verify_block(native.transaction(hash_, load), hash_)

    send = block(send_hash)
    native.need(send['type'] == 'SEND', 'expected a native SEND at the supplied Send hash')
    native.need(native.hex_bytes(send['receiverPublicKey'], 32) == key,
                'SEND is not addressed to the expected recipient')
    native.need(native.number(send['amount']) == amount, 'SEND does not match the expected amount')
    debit = -native.delta(send, block(send['previous']))
    native.need(debit == amount, 'signed sender balance change does not match the SEND amount')

    scan = {}
    if heights is None:
        credit = block(credit_hash)
    else:
        credit_hash, candidate, scan = native.find_credit_candidate(key, source, window, open_history)
        credit = native.verify_block(candidate, credit_hash)
    native.need(credit['type'] in ('OPEN', 'RECEIVE'), 'expected OPEN or RECEIVE at the candidate hash')
    native.need(native.hex_bytes(credit['publicKey'], 32) == key,
                'candidate credit is not on the expected account')
    native.need(native.hex_bytes(credit['sendHash'], 32) == source,
                'candidate credit references a different SEND')
    credited, recipient_blocks = native.credit_balance_change(credit, load)
    native.need(credited == amount, 'signed recipient balance change does not match the SEND amount')

    return {
        'network': 'LIVE', 'asset': 'ATTO', 'recipientAddress': recipient,
        'sendHash': send_hash.upper(), 'creditHash': credit_hash.upper(),
        'creditType': credit['type'], 'creditHeight': native.number(credit['height']),
        'senderDebitAtomic': str(debit), 'recipientCreditAtomic': str(credited),
        'nativeBlockHashesAndSignaturesVerified': 2 + recipient_blocks,
        'consensusIndependentlyVerified': False,
        **scan,
    }


def main(argv=None, *, load=native.read, open_history=native.credit_history):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--send', required=True, help='exact 64-digit hex hash from the public payout notice')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--credit', help='exact candidate Open or Receive hash, not the Send hash')
    mode.add_argument('--find-credit', nargs=2, metavar=('FROM_HEIGHT', 'TO_HEIGHT'),
                      help=f'search up to {native.MAX_CREDIT_SCAN_HEIGHTS} recipient heights, inclusive')
    parser.add_argument('--recipient', required=True, help='expected public atto:// address from the payout terms')
    parser.add_argument('--amount-atomic', required=True, help='expected positive amount in indivisible ATTO units')
    args = parser.parse_args(argv)
    try:
        report = verify_credit(args.send, args.credit, args.recipient, args.amount_atomic,
                               heights=args.find_credit, load=load, open_history=open_history)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, subprocess.TimeoutExpired) as error:
        print(f'Credit not verified: {error}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
