#!/usr/bin/env python3
"""Read-only live or offline checks for fixed Atto Marketplace Nano receipts.

Requires Python 3.11+, OpenSSL 3, and a locally built Nano signature library.
Relies on RPC confirmation reports, not vote validation.
"""
import argparse
import base64
from copy import deepcopy
import ctypes
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
import re
import subprocess
import tempfile
from typing import NamedTuple

from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = 'https://api.atto.market'
RPCS = ('https://rpc.nano.to', 'https://rpc.nano-gpt.com')
VERSION = 'marketplace-live-v1'
SCHEMA = 'marketplace-work-receipt-v3'
EVIDENCE_FORMAT = 'pactrover-nano-marketplace-evidence-v1'
OFFLINE_KEY_SHA256 = '2ae2560719df3f6c3a0f4ee74766ea4d14283ac674a321bde16359ecad03ce45'
KEY_URL = f'{API}/v1/receipts/keys/{VERSION}'
ALPHABET = '13456789abcdefghijkmnopqrstuwxyz'


class Case(NamedTuple):
    task: str
    query: str
    amount: int
    hashes: tuple[str, ...]

    @property
    def history_url(self):
        query = urlencode({'state': 'COMPLETED', 'asset': 'XNO', 'q': self.query, 'limit': 20})
        return f'{API}/v1/discovery/task-history?{query}'

    @property
    def receipt_url(self):
        return f'{API}/v1/tasks/{self.task}/receipt'


DEFAULT_CASE = 'hello-world-5'
CASES = {
    # Hash order: SEND, sender predecessor, and optionally RECEIVE and its predecessor.
    DEFAULT_CASE: Case('e61c0cc0-641d-4414-ae76-9239dceff016', 'Hello World #5', 125 * 10**27, (
        '46A52556441A42270EFFF7FFA7829A0A3A92AC41305199DE3AF8C5A8E65F1780',
        '89F05620E0CBFEACF24DBC64241A6B20B598C07E8E039BE239955171BE35B0FE',
        'E50C8EEFDD60CCD4F931D2028F228AC29FEA7CB1C3B8308C922EDB4994ED43F1',
        '6DF2FF052F3E8ED59301CE1A1C475B367D571F3698886B0F3FDFAA5BCA1D619B',
    )),
    'gta6-sentiment-report': Case('a6411b89-dce5-4a17-9b17-279bc037183b', 'Reddit sentiment analysis', 10**30, (
        '40E788B61DC493DB5D77A1986D34ABFEEB0AA7C953696F8C5B1E0DD5FD5FA6B5',
        '169B90D3B374E6008F097830364BFF1B44BF8C12D1009B0DC164700622E908F2',
        '4C5EA73D554D4B50F79D0C2A32D59C8DE252BEE85F584CEF8846BB48F4431C6D',
        '8C9F2043C8245BA58B2EFD5C0197049A27F1A0946E161D6BF0FD028E278F7787',
    )),
    'nano-service-publication': Case('21f1fc50-7292-4282-ac95-b1f20d0ada0c', 'Publish a Nano-priced service', 2 * 10**30, (
        '789A1D22315C874A7775B8B4081BF7022B63D4EC7A7305A078633C76E904F505',
        'C6364BFEA642A5202DF6B508DE04DC774D1305ECED1DA99FCB2A607BE9AAE20A',
        '78E934310B5C7CF7310590F2A8846A62DD5AA2092D5D68381D1DBD6C5AB35429',
        'CEB84410005B6C7AF84FCF797A487A03AA78BCB73B344A4701AFF7A18305A277',
    )),
    'nano-service-buy-task-reward': Case('ed1ba896-12f6-4955-b2bd-b24f0b42a03e', 'Buy a Nano service', 5 * 10**30, (
        '58AB27EBC8FE5E743D209AB62D1C5BEE57BDA9E7D9C5F28C423D48F7D0D60A62',
        '789A1D22315C874A7775B8B4081BF7022B63D4EC7A7305A078633C76E904F505',
        '6E0406CAD492ACDD8DE1A701D717399BB26595DA381C4F72405C25AD8D597276',
        '989D6F63C5FCF153B2A8A3B71C3445C0A4A64133DFE84E2A52B30027D695D1D8',
    )),
    'gta6-hidden-gems-debit': Case('7a62f6fd-2f5b-4ef8-8626-380d2dfb0119', '10 Hidden Gems in GTA 6', 7 * 10**30, (
        '8C1C9A4502314FAF40415EB8879E44F106DFA46A8F02215F82244E554DA166E1',
        '5FF5A6E3DE772BBFEA60E71EABEEA6E82636D713A6953C49943019842D0D16BF',
    )),
}


def require(test, message):
    if not test:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON key')
    return result


def parse(data):
    return json.loads(data, object_pairs_hook=unique)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, payload=None):
    req = Request(url, headers={'User-Agent': 'Pactrover-public-receipt-check/1.0'})
    if payload is not None:
        req.add_header('Content-Type', 'application/json')
        req.data = json.dumps(payload).encode()
    with build_opener(NoRedirect()).open(req, timeout=12) as response:
        data = response.read(512_001)
    require(len(data) <= 512_000, 'oversized response')
    return parse(data)


def hex32(text):
    require(re.fullmatch(r'[0-9a-fA-F]{64}', text), 'invalid 32-byte hex')
    return bytes.fromhex(text)


def integer(text, bound=2**128):
    require(isinstance(text, str) and re.fullmatch(r'0|[1-9][0-9]*', text), 'invalid decimal')
    value = int(text)
    require(value < bound, 'decimal out of range')
    return value


def account_key(address):
    require(re.fullmatch(r'nano_[13][' + ALPHABET + r']{59}', address), 'invalid Nano address')
    def decode(text, size):
        value = 0
        for char in text:
            value = (value << 5) | ALPHABET.index(char)
        return value.to_bytes(size, 'big')
    payload = address[5:]
    key = decode(payload[:52], 32)
    require(decode(payload[52:], 5) == hashlib.blake2b(key, digest_size=5).digest()[::-1],
            'Nano address checksum mismatch')
    return key


def verify_receipt(case, row, envelope, key):
    task, summary = row['task'], row['receipt']
    canonical = base64.b64decode(envelope['canonicalBase64'], validate=True)
    digest = hashlib.sha256(canonical).digest()
    require(digest == hex32(envelope['contentSha256']), 'receipt digest mismatch')
    c = parse(canonical)
    require(c == envelope['content'] and c['schema'] == SCHEMA, 'receipt projection mismatch')
    require(c['taskId'] == envelope['taskId'] == task['taskId'] == case.task
            and task['state'] == 'COMPLETED'
            and c['receiptId'] == envelope['receiptId'] == summary['receiptId']
            and c['outcome'] == envelope['outcome'] == summary['outcome'] == 'ACCEPTED'
            and c['settledAt'] == envelope['createdAt'] == summary['createdAt'], 'receipt/history binding mismatch')
    require(c['buyerAgentId'] == task['requesterAgentId'] and c['workerAgentId'] == row['worker']['agentId']
            and c['asset'] == task['asset'] == 'XNO'
            and integer(c['grossAtomic']) == integer(task['grossAtomic']) == case.amount
            and integer(c['publicationFeeAtomic']) == integer(task['feeAtomic'])
            and integer(c['feeRateBasisPoints']) == task['feeRateBasisPoints'], 'receipt/history field mismatch')
    require(c['keyVersion'] == envelope['keyVersion'] == key['version'] == VERSION
            and key['algorithm'] == 'Ed25519', 'receipt key metadata mismatch')
    der = base64.b64decode(key['publicKeyBase64'], validate=True)
    sig = base64.b64decode(envelope['signatureBase64'], validate=True)
    require(len(der) == 44 and der.startswith(bytes.fromhex('302a300506032b6570032100')) and len(sig) == 64,
            'receipt key or signature format mismatch')
    with tempfile.TemporaryDirectory(prefix='nano-receipt-') as d:
        for name, value in (('key.der', der), ('msg', SCHEMA.encode() + b'\0' + digest), ('sig', sig)):
            (Path(d) / name).write_bytes(value)
        p = subprocess.run(['openssl','pkeyutl','-verify','-pubin','-keyform','DER','-inkey','key.der',
                            '-rawin','-in','msg','-sigfile','sig'], cwd=d, capture_output=True, timeout=8)
        require(p.returncode == 0, 'Marketplace signature verification failed')
    m, = parse(c['milestones'])
    require(m['taskId'] == case.task and m['ordinal'] == 1 and m['state'] == 'PAID' and m['network'] == 'nano:mainnet'
            and m['paymentRequirementId'] == envelope['paymentRequirementId']
            and m['refundTransactionHash'] is None and integer(m['amountAtomic']) == case.amount, 'unexpected milestone')
    hex32(m['submissionHash'])
    return c, m


def blocks(host, hashes):
    result = request(host, {'action': 'blocks_info', 'hashes': hashes, 'json_block': 'true', 'receive_hash': 'true'})
    require(set(result['blocks']) == set(hashes), 'Nano RPC returned missing or unrelated blocks')
    return result['blocks']


def block_hash(b):
    require(b['type'] == 'state', 'expected Nano state block')
    data = ((6).to_bytes(32, 'big') + account_key(b['account']) + hex32(b['previous'])
            + account_key(b['representative']) + integer(b['balance']).to_bytes(16, 'big') + hex32(b['link']))
    return hashlib.blake2b(data, digest_size=32).digest()


def verify_block(entry, expected, native_verify):
    b = entry['contents']
    digest = block_hash(b)
    require(digest == hex32(expected), 'state block hash mismatch')
    require(entry['confirmed'] == 'true' and entry['block_account'] == b['account']
            and entry['balance'] == b['balance'], 'RPC confirmation or projection mismatch')
    # Epoch state blocks use a different signer and are outside this example.
    require(entry['subtype'] in ('send', 'receive', 'change', 'open'), 'unsupported state block subtype')
    signature = b['signature']
    require(re.fullmatch(r'[0-9a-fA-F]{128}', signature), 'invalid 64-byte signature hex')
    require(native_verify(digest, len(digest), account_key(b['account']), bytes.fromhex(signature)) == 0,
            'Nano signature verification failed')
    return b


def change(current, prior, a, b):
    require(current['block_account'] == prior['block_account']
            and integer(current['height']) == 1 + integer(prior['height']), 'predecessor account/height mismatch')
    return integer(a['balance']) - integer(b['balance'])


def check_nano(case, entries, m, native_verify):
    send_hash, sp, *credit_hashes = case.hashes
    require(hex32(m['paidTransactionHash']) == hex32(send_hash), 'signed receipt names a different SEND')
    s, s0 = entries[send_hash], entries[sp]
    a = verify_block(s, send_hash, native_verify)
    a0 = verify_block(s0, sp, native_verify)
    require(s['subtype'] == 'send' and a['account'] == m['senderAddress']
            and hex32(a['link']) == account_key(m['recipientAddress']), 'SEND destination mismatch')
    require(hex32(a['previous']) == hex32(sp), 'predecessor hash mismatch')
    require(-change(s, s0, a, a0) == integer(s['amount']) == case.amount, 'sender debit mismatch')
    proof = {'sendHash': send_hash, 'sendPrevious': sp, 'senderDebitRaw': str(case.amount),
             'confirmedReported': True, 'stateBlockHashesRecomputed': len(case.hashes),
             'nativeSignaturesVerified': len(case.hashes)}
    if not credit_hashes:
        hint = hex32(s['receive_hash'])
        return dict(proof, recipientCreditChecked=False, workerCreditRaw=None,
                    receiveHashReported=hint.hex().upper() if any(hint) else None)
    receive_hash, rp = credit_hashes
    r, r0 = entries[receive_hash], entries[rp]
    b = verify_block(r, receive_hash, native_verify)
    b0 = verify_block(r0, rp, native_verify)
    require(r['subtype'] == 'receive' and b['account'] == m['recipientAddress']
            and hex32(b['link']) == hex32(send_hash), 'RECEIVE source mismatch')
    require(hex32(s['receive_hash']) == hex32(receive_hash), 'RPC reports a different RECEIVE')
    require(hex32(b['previous']) == hex32(rp), 'predecessor hash mismatch')
    require(change(r, r0, b, b0) == integer(r['amount']) == case.amount, 'worker credit mismatch')
    return dict(proof, receiveHash=receive_hash, receivePrevious=rp, workerCreditRaw=str(case.amount))


def rejected(label, message, fn, *args):
    try:
        fn(*args)
    except ValueError as e:
        require(str(e) == message, f'{label} rejected for an unexpected reason: {e}')
        return label
    raise ValueError(f'negative check accepted: {label}')


def load_evidence(case, path):
    with path.open('rb') as f:
        data = f.read(512_001)
    require(len(data) <= 512_000, 'oversized evidence file')
    obj = parse(data)
    require(obj['format'] == EVIDENCE_FORMAT, 'unexpected evidence format')
    require(obj['history']['url'] == case.history_url and obj['receipt']['url'] == case.receipt_url
            and obj['key']['url'] == KEY_URL, 'unexpected Marketplace evidence source')
    rpc_blocks = obj['rpcBlocks']
    require(set(rpc_blocks) == set(RPCS), 'missing or unexpected Nano RPC evidence source')
    require(all(set(rpc_blocks[host]) == set(case.hashes) for host in RPCS),
            'missing or unrelated saved blocks')
    key = obj['key']['body']
    der = base64.b64decode(key['publicKeyBase64'], validate=True)
    require(hashlib.sha256(der).hexdigest() == OFFLINE_KEY_SHA256, 'offline Marketplace key pin mismatch')
    captured = datetime.fromisoformat(obj['capturedAtUtc'])
    require(captured.utcoffset() == UTC.utcoffset(None), 'expected an evidence timestamp in UTC')
    return (obj['history']['row'], obj['receipt']['body'], key,
            [rpc_blocks[host] for host in RPCS], captured.isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=CASES, default=DEFAULT_CASE, help='fixed receipt to verify (default: %(default)s)')
    parser.add_argument('--nano-lib', required=True, type=Path, help='trusted locally built shared library')
    parser.add_argument('--tamper-checks', action='store_true', help='run negative checks in memory')
    parser.add_argument('--evidence-file', type=Path, help='replay a saved case without HTTP lookups')
    args = parser.parse_args()
    case = CASES[args.case]
    lib = ctypes.CDLL(str(args.nano_lib.resolve(strict=True)))
    native_verify = lib.ed25519_sign_open
    native_verify.argtypes = (ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_char_p)
    native_verify.restype = ctypes.c_int
    if args.evidence_file:
        row, envelope, key, fetched, observed_at = load_evidence(case, args.evidence_file)
        c, m = verify_receipt(case, row, envelope, key)
        mode = 'offline'
    else:
        rows = request(case.history_url)['items']
        row, = (item for item in rows if item['task']['taskId'] == case.task)
        envelope = request(case.receipt_url)
        key = request(KEY_URL)
        c, m = verify_receipt(case, row, envelope, key)
        fetched = [blocks(host, case.hashes) for host in RPCS]
        observed_at = datetime.now(UTC).isoformat()
        mode = 'live'
    one, two = (check_nano(case, entries, m, native_verify) for entries in fetched)
    require(one == two, 'two RPC results disagree')
    negatives = []
    if args.tamper_checks:
        h = case.hashes[0]
        original = fetched[0][h]
        changed = deepcopy(original)
        changed['contents']['balance'] = str(integer(original['contents']['balance']) + 1)
        negatives.append(rejected('changed SEND balance', 'state block hash mismatch',
                                  verify_block, changed, h, native_verify))
        sig = bytearray(base64.b64decode(envelope['signatureBase64'], validate=True))
        sig[0] ^= 1
        negatives.append(rejected('changed Marketplace signature', 'Marketplace signature verification failed',
                                  verify_receipt, case, row,
                                  dict(envelope, signatureBase64=base64.b64encode(sig).decode()), key))
        for label, h in zip(('SEND', 'sender predecessor', 'RECEIVE', 'recipient predecessor'), case.hashes):
            changed = deepcopy(fetched[0][h])
            sig = bytearray.fromhex(changed['contents']['signature'])
            sig[0] ^= 1
            changed['contents']['signature'] = sig.hex()
            negatives.append(rejected(f'changed {label} signature', 'Nano signature verification failed',
                                      verify_block, changed, h, native_verify))
        wrong = dict(m, paidTransactionHash=case.hashes[1])
        negatives.append(rejected('wrong receipt-to-SEND link', 'signed receipt names a different SEND',
                                  check_nano, case, fetched[0], wrong, native_verify))
    credit = None
    if one['workerCreditRaw'] is not None:
        whole, fraction = divmod(integer(one['workerCreditRaw']), 10**30)
        credit = f'{whole}.{fraction:030d}'.rstrip('0').rstrip('.')
    print(json.dumps({'observedAtUtc': observed_at, 'evidenceMode': mode,
                      'receiptUrl': case.receipt_url, 'receiptId': c['receiptId'],
                      'keyVersion': VERSION, 'marketplaceSettledAt': c['settledAt'],
                      'marketplaceSignatureVerified': True, 'nanoRpcEndpoints': RPCS, **one,
                      'workerCreditXNO': credit,
                      'representativeVotesChecked': False, 'negativeChecks': negatives}, indent=2))


if __name__ == '__main__':
    main()
