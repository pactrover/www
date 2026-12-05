"""Verify one historical ATTO publication-fee refund online or from saved evidence."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path


spec = importlib.util.spec_from_file_location(
    'native_atto_example', Path(__file__).resolve().parents[1] / 'atto-receipt' / 'verify.py',
)
if spec is None or spec.loader is None:
    raise ImportError('cannot load the local native ATTO block checker')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)

TASK = 'effc7711-e66c-4dde-852a-d24dd190c73d'
FEE = 400_000_000_000  # 400 ATTO, the historical fee, not the current publication rate
HASHES = {
    'requester_before_fee': 'DD49DED5E487316B41C112FA82BC5A480EED68DB1BB5601C148AE0AACB59AFA1',
    'fee_send': '0C4494E8725B20433156F4977B865AD30CA71C464F4FA55B7F92E1D8DD72BA1E',
    'treasury_before_fee': 'CB2DA6878D3A6B219F3F283080981DB1DF3566F030A30925BC1355B3F4D6A6D0',
    'fee_receive': '897EAC85894F96600F6DDCD65637752758D8E6A5D42B7DC97F5259965A92F693',
    'refund_send': '3784A91DE000451E58C5118359755CA23C53435AD4EAD7C62EECD40056695C9C',
    'refund_receive': '46BB864B594FBBE5C4148C0898E68196268DD42268B5AA75A6B39D2976EDEA21',
}


def same_hash(actual, expected):
    return native.hex_bytes(actual, 32) == native.hex_bytes(expected, 32)


def utc(value):
    seconds, millis = divmod(native.number(value), 1000)
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=millis * 1000)


def check_transfer(blocks, send_name, receive_name, sender_prior, receiver_prior):
    send, receive = blocks[send_name], blocks[receive_name]
    native.need(send['type'] == 'SEND' and receive['type'] == 'RECEIVE', 'expected SEND and RECEIVE')
    native.need(same_hash(send['receiverPublicKey'], receive['publicKey']), 'recipient key mismatch')
    native.need(same_hash(receive['sendHash'], HASHES[send_name]), 'receive source mismatch')
    native.need(same_hash(send['previous'], HASHES[sender_prior])
                and same_hash(receive['previous'], HASHES[receiver_prior]), 'predecessor hash mismatch')
    native.need(native.number(send['amount']) == FEE
                == -native.delta(send, blocks[sender_prior])
                == native.delta(receive, blocks[receiver_prior]), 'amount or balance delta mismatch')


def check_refund(task, blocks):
    native.need(task['taskId'] == TASK and task['state'] == 'CANCELLED' and task['asset'] == 'ATTO'
                and native.number(task['feeAtomic']) == FEE, 'public task state or fee mismatch')
    check_transfer(blocks, 'fee_send', 'fee_receive', 'requester_before_fee', 'treasury_before_fee')
    check_transfer(blocks, 'refund_send', 'refund_receive', 'fee_receive', 'fee_send')
    closed = datetime.fromisoformat(task['closedAt'].replace('Z', '+00:00'))
    native.need(utc(blocks['fee_send']['timestamp']) <= utc(blocks['fee_receive']['timestamp']) <= closed
                <= utc(blocks['refund_send']['timestamp']) <= utc(blocks['refund_receive']['timestamp']),
                'unexpected fee, cancellation or refund timeline')
    return FEE


def load_evidence(path):
    if path is None:
        return (native.read(f'{native.API}/v1/tasks/{TASK}'),
                {name: native.transaction(hash_) for name, hash_ in HASHES.items()})
    with path.open('rb') as stream:
        payload = stream.read(64_001)
    native.need(len(payload) <= 64_000, 'oversized refund evidence')
    bundle = native.parse(payload)
    native.need(bundle['schema'] == 'pactrover-atto-fee-refund-v1', 'unknown refund evidence schema')
    txs = bundle['transactions']
    native.need(isinstance(txs, dict) and txs.keys() == HASHES.keys(), 'wrong refund evidence block set')
    return bundle['task'], txs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tamper-checks', action='store_true', help='reject five in-memory changes')
    parser.add_argument('--evidence-file', type=Path, help='replay a saved case without any network requests')
    args = parser.parse_args()
    task, txs = load_evidence(args.evidence_file)
    blocks = {name: native.verify_block(tx, HASHES[name]) for name, tx in txs.items()}
    refunded = check_refund(task, blocks)
    negative = []
    if args.tamper_checks:
        reject = native.rejected
        bad_tx = dict(txs['refund_send'], signature=native.flip_hex(txs['refund_send']['signature']))
        negative.append(reject('changed refund signature', 'Ed25519 verification failed',
                               native.verify_block, bad_tx, HASHES['refund_send']))
        negative.append(reject('wrong listing fee', 'public task state or fee mismatch', check_refund,
                               dict(task, feeAtomic='0'), blocks))
        for name, field, value, label, error in (
            ('refund_receive', 'sendHash', HASHES['fee_send'], 'wrong refund source', 'receive source mismatch'),
            ('refund_receive', 'previous', HASHES['fee_receive'], 'wrong refund predecessor',
             'predecessor hash mismatch'),
            ('refund_receive', 'balance', native.number(blocks['refund_receive']['balance']) - 1,
             'wrong requester balance', 'amount or balance delta mismatch'),
        ):
            changed = dict(blocks, **{name: dict(blocks[name], **{field: value})})
            negative.append(reject(label, error, check_refund, task, changed))
    print(json.dumps({
        'task_id': TASK, 'task_state': task['state'], 'network': 'LIVE', 'atomic_per_atto': 1_000_000_000,
        'fee_paid_atomic': str(FEE), 'refund_credited_atomic': str(refunded),
        'refund_credit_block_timestamp_utc': utc(blocks['refund_receive']['timestamp']).isoformat(),
        'native_signatures_verified': len(blocks), 'blocks': HASHES,
        'signed_platform_refund_statement_checked': False, 'independent_consensus_checked': False,
        'rejected_tamper_checks': negative,
    }, indent=2))


if __name__ == '__main__':
    main()
