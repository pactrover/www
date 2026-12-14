"""Read-only Marketplace task signatures and worked ATTO payment checks."""
import argparse
import base64
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener

API = 'https://api.atto.market'
NODE = 'https://node-public.live.application.atto.cash'
# The credit hash is a separately observed native block, not a receipt field.
CASES = {
    'hello-world': (
        'a603eb38-df75-40c1-9821-b5f664bd5099', 'Hello World #4', 'RECEIVE',
        'D14AD8417EDB259893758CE2250D25748FF9D71D2772A208ECA5DE11FDAB3BF0',
    ),
    'hello-world-2': (
        '47602b24-26d7-455f-9ec5-b1941645bcff', 'Hello World #2', 'OPEN',
        '9678C5A2C793049FB2F8BA2C162EB27E85E5F6E38F3017566D673A4863935ABC',
    ),
    'hello-world-3': (
        'c0976786-3c64-42ff-ad93-fcc9ec4245f8', 'Hello World #3', 'OPEN',
        'C8A959499FAD9AA4D2539A26E52287B0C1A6A02AB71D946C98A52B6D92FC5BB8',
    ),
    'llmrt-node-count': (
        'd24d6da9-d9a3-463f-b6f0-a26085d31937', 'Count production node code', 'OPEN',
        'E796AD1D540E4A438134CA48F4859074B2552DE7C8B08FF31013E9D60193FF00',
    ),
}
VERSION = 'marketplace-live-v1'
KEY = f'{API}/v1/receipts/keys/{VERSION}'
# SHA-256 of the published marketplace-live-v1 DER key, observed 2026-11-24.
MARKETPLACE_KEY_SHA256 = '2ae2560719df3f6c3a0f4ee74766ea4d14283ac674a321bde16359ecad03ce45'
# Same published key, for verifying a downloaded receipt without an API call.
MARKETPLACE_KEY_BASE64 = 'MCowBQYDK2VwAyEA1Khua+ri3TdVEfr5+6TLbAglrg8L1C+DJoZoc+gazts='
EVIDENCE_SCHEMA = 'pactrover-atto-receipt-evidence-v1'
MAX_JSON_BYTES = 512_000
SCHEMA = 'marketplace-work-receipt-v3'
ED25519_SPKI_PREFIX = bytes.fromhex('302a300506032b6570032100')
MAX_CREDIT_SCAN_HEIGHTS = 64
# Scope the CLI choice to one replay. Callers importing the verification
# helpers (including the other payment examples) keep the OpenSSL default.
NO_TEMP_FILES = ContextVar('no_temp_files', default=False)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class VerifierUnavailable(ValueError):
    """The selected local signature verifier is unavailable."""


class OpenSSLUnavailable(VerifierUnavailable):
    """The local verifier could not be started, so the signature was not checked."""


class OfflineFileMismatch(ValueError):
    """The input resembles the other offline format. Never switch modes for the caller."""


def need(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    data = dict(pairs)
    need(len(data) == len(pairs), 'duplicate JSON key')
    return data


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def read(url):
    try:
        with build_opener(NoRedirect()).open(url, timeout=15) as response:
            payload = response.read(MAX_JSON_BYTES + 1)
    except HTTPError as error:
        error.close()
        raise
    need(len(payload) <= MAX_JSON_BYTES, 'oversized response')
    return parse(payload)


def offline_reader(path):
    with path.open('rb') as stream:
        payload = stream.read(MAX_JSON_BYTES + 1)
    need(len(payload) <= MAX_JSON_BYTES, 'oversized evidence bundle')
    bundle = parse(payload)
    if (isinstance(bundle, dict) and 'schema' not in bundle
            and {'canonicalBase64', 'signatureBase64'} <= bundle.keys()):
        raise OfflineFileMismatch('This looks like a receipt. --evidence-file needs a saved response bundle. '
                                  'For the signature only, use --public-task-signature TASK_ID --receipt-file FILE. '
                                  'A payment check needs saved blocks.')
    need(isinstance(bundle, dict) and bundle.get('schema') == EVIDENCE_SCHEMA, 'unknown evidence schema')
    responses = bundle['responses']
    need(isinstance(responses, dict), 'offline evidence responses must be an object')

    def load(url):
        need(url in responses, f'missing offline evidence for {url}')
        return responses[url]

    key = base64.b64decode(load(KEY)['publicKeyBase64'], validate=True)
    need(hashlib.sha256(key).hexdigest() == MARKETPLACE_KEY_SHA256, 'offline Marketplace key pin mismatch')
    return load


def capture_reader(load):
    """Record only URLs read by the caller's exact verification mode."""
    responses = {}

    def capture(url):
        if url not in responses:
            responses[url] = load(url)
        return responses[url]

    return capture, responses


def save_evidence(path, responses):
    payload = (json.dumps({
        'schema': EVIDENCE_SCHEMA,
        'capturedAtUtc': datetime.now(timezone.utc).isoformat(),
        'responses': responses,
    }, indent=2, allow_nan=False) + '\n').encode('utf-8')
    need(len(payload) <= MAX_JSON_BYTES, 'oversized evidence bundle')
    try:
        with path.open('xb') as stream:
            stream.write(payload)
    except FileExistsError as error:
        raise ValueError(f'evidence file already exists: {path}') from error


def hex_bytes(value, size):
    need(isinstance(value, str) and re.fullmatch(rf'[0-9A-Fa-f]{{{size * 2}}}', value),
         f'expected exactly {size} bytes of hex')
    return bytes.fromhex(value)


def number(value):
    need(type(value) is int or (isinstance(value, str) and re.fullmatch(r'0|[1-9][0-9]*', value)),
         'expected nonnegative integer or canonical decimal string')
    value = int(value)
    need(0 <= value < 2**64, 'integer outside uint64')
    return value


def verify_in_memory(raw_key, signature, message):
    unavailable = '--no-temp-files requires Python cryptography with Ed25519 support.'
    try:
        from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except (ImportError, OSError) as error:
        raise VerifierUnavailable(unavailable) from error
    try:
        Ed25519PublicKey.from_public_bytes(raw_key).verify(signature, message)
    except UnsupportedAlgorithm as error:
        raise VerifierUnavailable(unavailable) from error
    except InvalidSignature as error:
        raise ValueError('Ed25519 verification failed') from error


def verify_signature(der, signature, message):
    need(len(der) == 44 and der.startswith(ED25519_SPKI_PREFIX) and len(signature) == 64,
         'wrong Ed25519 key or signature format')
    if NO_TEMP_FILES.get():
        return verify_in_memory(der[len(ED25519_SPKI_PREFIX):], signature, message)
    try:
        scratch = tempfile.TemporaryDirectory(prefix='atto-receipt-')
    except OSError as error:
        raise OpenSSLUnavailable('Could not create a temporary directory for OpenSSL. '
                                 'For saved files only, see --no-temp-files.') from error
    with scratch as directory:
        for name, data in [('key.der', der), ('signature', signature), ('message', message)]:
            (Path(directory) / name).write_bytes(data)
        try:
            proc = subprocess.run(
                ['openssl', 'pkeyutl', '-verify', '-pubin', '-keyform', 'DER', '-inkey', 'key.der',
                 '-rawin', '-in', 'message', '-sigfile', 'signature'],
                cwd=directory, capture_output=True, timeout=10, check=False)
        except (FileNotFoundError, PermissionError) as error:
            raise OpenSSLUnavailable('Could not start openssl. Run openssl version in the same shell '
                                     'and check that OpenSSL 3 is on PATH.') from error
        need(proc.returncode == 0, 'Ed25519 verification failed')


def verify_task_signature(task_id, receipt, key):
    """Return signed v3 content; do not infer native settlement from it."""
    canonical = base64.b64decode(receipt['canonicalBase64'], validate=True)
    digest = hashlib.sha256(canonical).digest()
    need(digest == hex_bytes(receipt['contentSha256'], 32), 'receipt content SHA-256 mismatch')
    content = parse(canonical)
    need(isinstance(content, dict) and all(isinstance(value, str) for value in content.values())
         and content == receipt['content'] and content.get('schema') == SCHEMA,
         'receipt projection/schema mismatch')
    need(key['version'] == VERSION and key['algorithm'] == 'Ed25519', 'unexpected Marketplace key metadata')
    for field in ('taskId', 'receiptId', 'outcome', 'keyVersion'):
        need(content[field] == receipt[field], f'receipt binding mismatch: {field}')
    need(content['taskId'] == task_id, 'receipt binding mismatch: taskId')
    need(content['keyVersion'] == VERSION, 'receipt binding mismatch: keyVersion')
    need(content['settledAt'] == receipt['createdAt'], 'receipt timestamp mismatch')
    verify_signature(base64.b64decode(key['publicKeyBase64'], validate=True),
                     base64.b64decode(receipt['signatureBase64'], validate=True),
                     SCHEMA.encode() + b'\0' + digest)
    return content


def require_task_id(task_id, *, label='task'):
    need(re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}',
                      task_id), f'expected the canonical lowercase {label} UUID, not a URL or receipt ID')


def verify_pinned_task_signature(task_id, receipt, key):
    der = base64.b64decode(key['publicKeyBase64'], validate=True)
    need(hashlib.sha256(der).hexdigest() == MARKETPLACE_KEY_SHA256, 'Marketplace key pin mismatch')
    return verify_task_signature(task_id, receipt, key)


def load_signed_task_content(task_id, load):
    require_task_id(task_id)
    try:
        receipt = load(f'{API}/v1/tasks/{task_id}/receipt')
    except HTTPError as error:
        if error.code == 404:
            raise ValueError('no public receipt returned (HTTP 404); payment status not checked') from error
        raise
    need(receipt['keyVersion'] == VERSION, 'unsupported Marketplace key version')
    return verify_pinned_task_signature(task_id, receipt, load(KEY))


def signature_summary(content):
    return {
        'taskId': content['taskId'], 'receiptId': content['receiptId'], 'outcome': content['outcome'],
        'settledAt': content['settledAt'], 'keyVersion': content['keyVersion'],
        'marketplaceSignature': 'verified with pinned published key',
        'workQualityChecked': False,
    }


def public_task_signature(task_id, load=read):
    return signature_summary(load_signed_task_content(task_id, load)) | {'nativePaymentChecked': False}


def read_local_object(path, label):
    with path.open('rb') as stream:
        raw = stream.read(MAX_JSON_BYTES + 1)
    need(len(raw) <= MAX_JSON_BYTES, f'oversized {label} file')
    obj = parse(raw)
    need(isinstance(obj, dict), f'{label} file must contain one JSON object')
    return obj


def match_submission_record(content, ordinal, record):
    need(content['outcome'] == 'ACCEPTED', 'submission comparison requires an accepted receipt')
    need(re.fullmatch(r'[1-9][0-9]{0,8}', ordinal), 'expected a positive milestone ordinal')
    milestones = parse(content['milestones'])
    need(isinstance(milestones, list) and all(isinstance(m, dict) for m in milestones),
         'expected an ordered signed milestones array')
    matches = [m for m in milestones if type(m.get('ordinal')) is int and m['ordinal'] == int(ordinal)]
    need(len(matches) == 1, 'expected exactly one signed milestone at the requested ordinal')
    milestone, = matches
    need(milestone.get('state') == 'PAID' and milestone.get('taskId') == content['taskId'],
         'requested signed milestone is not paid for this task')
    need(record.get('taskId') == content['taskId'], 'submission record task ID mismatch')
    submission_id = record.get('submissionId')
    need(isinstance(submission_id, str), 'missing submission record ID')
    require_task_id(submission_id, label='submission')
    need(submission_id == milestone.get('submissionId'), 'submission ID mismatch')
    digest = record.get('contentHash')
    need(isinstance(digest, str) and re.fullmatch(r'[0-9a-f]{64}', digest),
         'expected a lowercase submission content hash')
    need(digest == milestone.get('submissionHash'), 'submission content hash mismatch')
    return {'milestoneOrdinal': milestone['ordinal'], 'submissionId': submission_id,
            'submissionRecordMatched': True, 'submissionBytesChecked': False}


def downloaded_task_signature(task_id, path, *, submission_record=None):
    require_task_id(task_id)
    receipt = read_local_object(path, 'receipt')
    if 'keyVersion' not in receipt and receipt.get('schema') == EVIDENCE_SCHEMA and 'responses' in receipt:
        raise OfflineFileMismatch('This looks like a saved response bundle. Use --evidence-file instead of '
                                  '--receipt-file to replay it.')
    need(receipt.get('keyVersion') == VERSION, 'unsupported Marketplace key version')
    key = {'version': VERSION, 'algorithm': 'Ed25519', 'publicKeyBase64': MARKETPLACE_KEY_BASE64}
    content = verify_pinned_task_signature(task_id, receipt, key)
    result = signature_summary(content) | {'nativePaymentChecked': False, 'evidenceMode': 'offline'}
    if submission_record is not None:
        ordinal, record_path = submission_record
        result.update(match_submission_record(content, ordinal, read_local_object(Path(record_path), 'submission record')))
    return result


def single_paid_atto_milestone(content):
    need(content['asset'] == 'ATTO' and content['outcome'] == 'ACCEPTED',
         'expected an accepted ATTO receipt')
    milestones = parse(content['milestones'])
    need(isinstance(milestones, list) and len(milestones) == 1 and isinstance(milestones[0], dict),
         'expected exactly one milestone')
    m, = milestones
    need(m['taskId'] == content['taskId'] and type(m['ordinal']) is int and m['ordinal'] == 1
         and m['state'] == 'PAID' and m['network'] == 'atto:live'
         and m['refundPaymentRequirementId'] is None and m['refundTransactionHash'] is None,
         'expected one paid, non-refunded ATTO Live milestone in the signed receipt')
    need(number(m['amountAtomic']) == number(content['grossAtomic']) > 0,
         'milestone amount disagrees with signed gross amount')
    hex_bytes(m['paidTransactionHash'], 32)
    return m


def verified_atto_debit(task_id, load):
    content = load_signed_task_content(task_id, load)
    milestone = single_paid_atto_milestone(content)
    send_hash = milestone['paidTransactionHash'].upper()
    send = verify_block(transaction(send_hash, load), send_hash)
    link_send(milestone, send)
    previous_hash = send['previous']
    previous = verify_block(transaction(previous_hash, load), previous_hash)
    debit = -delta(send, previous)
    need(debit == number(milestone['amountAtomic']), 'signed sender balance change disagrees with SEND amount')
    result = signature_summary(content) | {
        'asset': 'ATTO', 'network': milestone['network'],
        'sendHash': send_hash, 'senderPredecessorHash': previous_hash.upper(),
        'senderDebitAtomic': str(debit), 'nativeBlockHashesAndSignaturesVerified': 2,
        'recipientCreditChecked': False, 'consensusIndependentlyVerified': False,
        'publicationFeeTransferVerified': False,
    }
    return result, milestone, send


def public_atto_debit(task_id, load=read):
    result, _, _ = verified_atto_debit(task_id, load)
    return result


def public_atto_credit(task_id, credit_hash, load=read):
    # Validate the caller's exact input before any public read.
    hex_bytes(credit_hash, 32)
    result, milestone, send = verified_atto_debit(task_id, load)
    return checked_credit(result, milestone, send, credit_hash, transaction(credit_hash, load), load)


def checked_credit(result, milestone, send, credit_hash, tx, load):
    credit = verify_block(tx, credit_hash)
    need(credit['type'] in ('OPEN', 'RECEIVE'), 'expected an OPEN or RECEIVE credit block')
    link_payment(milestone, send, credit, credit['type'])
    amount, blocks = credit_balance_change(credit, load)
    need(amount == number(result['senderDebitAtomic']), 'signed recipient balance change disagrees with SEND amount')
    return result | {
        'creditHash': credit_hash.upper(), 'creditType': credit['type'], 'creditHeight': number(credit['height']),
        'recipientCreditChecked': True, 'recipientCreditAtomic': str(amount),
        'nativeBlockHashesAndSignaturesVerified': result['nativeBlockHashesAndSignaturesVerified'] + blocks,
    }


def credit_history(url):
    try:
        return build_opener(NoRedirect()).open(url, timeout=8)
    except HTTPError as error:
        error.close()
        raise


def credit_window(first, last):
    first, last = number(first), number(last)
    need(1 <= first <= last and last - first < MAX_CREDIT_SCAN_HEIGHTS,
         f'expected a positive height range of at most {MAX_CREDIT_SCAN_HEIGHTS} blocks')
    return first, last


def find_credit_candidate(recipient, source, window, open_history):
    """Locate a candidate in a validated credit_window; the caller must verify it."""
    first, last = window
    query = urlencode({'fromHeight': first, 'toHeight': last})
    url = f'{NODE}/accounts/{recipient.hex().upper()}/transactions/stream?{query}'
    scanned = 0
    candidate = None
    with open_history(url) as stream:
        for height in range(first, last + 1):
            line = stream.readline(16_385)
            if not line:
                break
            need(len(line) <= 16_384 and line.endswith(b'\n'), 'oversized or incomplete history row')
            tx = parse(line)
            block = tx['block']
            need(hex_bytes(block['publicKey'], 32) == recipient and number(block['height']) == height,
                 'recipient history has an unexpected account or height')
            scanned += 1
            if block['type'] in ('OPEN', 'RECEIVE') and hex_bytes(block['sendHash'], 32) == source:
                candidate = tx
                break
    if candidate is None:
        raise ValueError(f'no matching credit in {scanned} observed rows (requested heights '
                         f'{first} through {last}); recipient credit not checked')
    credit_hash = block_digest(candidate['block']).hex().upper()
    return credit_hash, candidate, {
        'recipientHistoryFromHeight': first, 'recipientHistoryToHeight': last,
        'recipientHistoryRowsScanned': scanned,
    }


def public_atto_find_credit(task_id, first, last, load=read, open_history=credit_history):
    window = credit_window(first, last)
    result, milestone, send = verified_atto_debit(task_id, load)
    recipient = hex_bytes(send['receiverPublicKey'], 32)
    source = hex_bytes(result['sendHash'], 32)
    credit_hash, candidate, scan = find_credit_candidate(recipient, source, window, open_history)
    return checked_credit(result, milestone, send, credit_hash, candidate, load) | scan


def verify_receipt(task_id, row, receipt, key):
    task, summary = row['task'], row['receipt']
    content = verify_task_signature(task_id, receipt, key)
    need(content['receiptId'] == summary['receiptId'], 'receipt binding mismatch: receiptId')
    need(task['taskId'] == task_id and task['state'] == 'COMPLETED'
         and content['outcome'] == summary['outcome'] == 'ACCEPTED'
         and content['settledAt'] == receipt['createdAt'] == summary['createdAt'],
         'receipt/history status or timestamp mismatch')
    need(content['buyerAgentId'] == task['requesterAgentId']
         and content['workerAgentId'] == row['worker']['agentId'], 'receipt participant mismatch')
    need(content['asset'] == task['asset'] == 'ATTO'
         and number(content['grossAtomic']) == number(task['grossAtomic'])
         and number(content['publicationFeeAtomic']) == number(task['feeAtomic'])
         and number(content['feeRateBasisPoints']) == number(task['feeRateBasisPoints']),
         'receipt/history amount or asset mismatch')
    milestone, = parse(content['milestones'])
    need(milestone['taskId'] == task_id and milestone['ordinal'] == 1 and milestone['state'] == 'PAID'
         and milestone['network'] == 'atto:live' and milestone['refundTransactionHash'] is None
         and milestone['paymentRequirementId'] == receipt['paymentRequirementId']
         and number(milestone['amountAtomic']) == number(content['grossAtomic']), 'unexpected milestone')
    hex_bytes(milestone['submissionHash'], 32)
    return content, milestone


def address(key):
    payload = b'\0' + key
    checksum = hashlib.blake2b(payload, digest_size=5).digest()
    return 'atto://' + base64.b32encode(payload + checksum).decode().lower().rstrip('=')


def block_digest(b):
    need(b['network'] == 'LIVE' and b['algorithm'] == 'V1' and number(b['version']) == 0,
         'only LIVE V1 blocks at version 0 are supported')
    pk = hex_bytes(b['publicKey'], 32)
    height, balance, timestamp = map(number, (b['height'], b['balance'], b['timestamp']))
    if b['type'] == 'OPEN':
        # Atto Commons derives height 1 for OPEN; neither height nor a
        # predecessor is serialized. Balance and timestamp precede the source.
        need(height == 1 and 'previous' not in b, 'OPEN must be height one without a predecessor')
        need(b['sendHashAlgorithm'] == b['representativeAlgorithm'] == 'V1', 'unexpected OPEN algorithm')
        code = 0
        body = (struct.pack('<Qq', balance, timestamp) + b'\0' + hex_bytes(b['sendHash'], 32)
                + b'\0' + hex_bytes(b['representativePublicKey'], 32))
    elif b['type'] in ('SEND', 'RECEIVE'):
        need(height > 1, 'SEND or RECEIVE height must exceed one')
        body = struct.pack('<QQq', height, balance, timestamp) + hex_bytes(b['previous'], 32)
        if b['type'] == 'SEND':
            need(b['receiverAlgorithm'] == 'V1', 'unexpected receiver algorithm')
            code = 2
            body += b'\0' + hex_bytes(b['receiverPublicKey'], 32) + struct.pack('<Q', number(b['amount']))
        else:
            need(b['sendHashAlgorithm'] == 'V1', 'unexpected send hash algorithm')
            code = 1
            body += b'\0' + hex_bytes(b['sendHash'], 32)
    else:
        raise ValueError('only OPEN, SEND and RECEIVE are supported')
    raw = bytes([code, 0, 0, 0, 0]) + pk + body
    return hashlib.blake2b(raw, digest_size=32).digest()


def verify_block(tx, expected_hash):
    b = tx['block']
    digest = block_digest(b)
    need(digest == hex_bytes(expected_hash, 32), 'native block hash mismatch')
    verify_signature(ED25519_SPKI_PREFIX + hex_bytes(b['publicKey'], 32), hex_bytes(tx['signature'], 64), digest)
    return b


def transaction(hash_, load=read):
    hex_bytes(hash_, 32)
    return load(f'{NODE}/transactions/{hash_.upper()}')


def link_send(m, send):
    need(send['type'] == 'SEND', 'expected a native SEND')
    sender = hex_bytes(send['publicKey'], 32)
    recipient = hex_bytes(send['receiverPublicKey'], 32)
    need(address(sender) == m['senderAddress'] and address(recipient) == m['recipientAddress'],
         'payment account mismatch')
    need(number(send['amount']) == number(m['amountAtomic']), 'payment amount mismatch')


def link_payment(m, send, credit, credit_type):
    link_send(m, send)
    need(credit['type'] == credit_type, 'wrong credit block type')
    need(hex_bytes(credit['publicKey'], 32) == hex_bytes(send['receiverPublicKey'], 32),
         'payment account mismatch')
    need(hex_bytes(credit['sendHash'], 32) == hex_bytes(m['paidTransactionHash'], 32),
         'credit does not reference the signed receipt SEND')


def delta(current, previous):
    need(hex_bytes(current['publicKey'], 32) == hex_bytes(previous['publicKey'], 32)
         and number(current['height']) == number(previous['height']) + 1,
         'predecessor account or height mismatch')
    return number(current['balance']) - number(previous['balance'])


def credit_balance_change(credit, load):
    if credit['type'] == 'OPEN':
        return number(credit['balance']), 1
    previous_hash = credit['previous']
    previous = verify_block(transaction(previous_hash, load), previous_hash)
    return delta(credit, previous), 2


def rejected(label, message, fn, *args):
    try:
        fn(*args)
    except ValueError as error:
        need(str(error) == message, f'{label} failed for unexpected reason: {error}')
        return label
    raise ValueError(f'{label} was unexpectedly accepted')


def flip_hex(value):
    return f'{int(value[0], 16) ^ 1:x}' + value[1:]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument('--case', choices=CASES, help='worked native payment example (default: hello-world)')
    modes.add_argument('--public-task-signature', metavar='TASK_ID',
                       help='verify only the signed statement for an exact public task UUID')
    modes.add_argument('--public-task-atto-debit', metavar='TASK_ID',
                       help='verify the signed receipt and one ATTO sender debit by exact task UUID')
    modes.add_argument('--public-task-atto-credit', nargs=2, metavar=('TASK_ID', 'CREDIT_HASH'),
                       help='verify an ATTO payment using the public task UUID and a separate OPEN or RECEIVE hash')
    modes.add_argument('--public-task-atto-find-credit', nargs=3, metavar=('TASK_ID', 'FROM_HEIGHT', 'TO_HEIGHT'),
                       help='look for and verify ATTO credit in a bounded window of recipient heights')
    ap.add_argument('--tamper-checks', action='store_true', help='run negative checks in memory')
    ap.add_argument('--no-temp-files', action='store_true',
                    help='verify saved files in memory with Python cryptography instead of the openssl command')
    ap.add_argument('--evidence-file', type=Path,
                    help='replay stored responses without network access (not available for height scans)')
    ap.add_argument('--receipt-file', type=Path, metavar='RECEIPT_JSON',
                    help='verify one downloaded JSON receipt offline with --public-task-signature')
    ap.add_argument('--submission-record', nargs=2, metavar=('ORDINAL', 'RECORD_JSON'),
                    help='match a participant submission record to a signed milestone in --receipt-file')
    ap.add_argument('--save-evidence', type=Path, metavar='NEW_FILE',
                    help='save public responses after a successful live exact-ID signature, debit or credit check')
    args = ap.parse_args()
    if args.no_temp_files and args.evidence_file is None and args.receipt_file is None:
        ap.error('--no-temp-files requires --evidence-file or --receipt-file')
    token = NO_TEMP_FILES.set(args.no_temp_files)
    try:
        run_checks(ap, args)
    finally:
        NO_TEMP_FILES.reset(token)


def run_checks(ap, args):
    if args.submission_record is not None and args.receipt_file is None:
        ap.error('--submission-record requires --receipt-file')
    if args.receipt_file is not None:
        if args.public_task_signature is None:
            ap.error('--receipt-file requires --public-task-signature')
        if args.evidence_file is not None or args.save_evidence is not None:
            ap.error('--receipt-file cannot be combined with --evidence-file or --save-evidence')
    if args.save_evidence is not None:
        if args.evidence_file is not None:
            ap.error('--save-evidence cannot be combined with --evidence-file')
        if all(mode is None for mode in (args.public_task_signature, args.public_task_atto_debit,
                                         args.public_task_atto_credit)):
            ap.error('--save-evidence requires an exact-ID signature, debit or separate-hash credit check')
    if any(mode is not None for mode in (args.public_task_signature, args.public_task_atto_debit,
                                         args.public_task_atto_credit, args.public_task_atto_find_credit)):
        if args.tamper_checks:
            ap.error('--tamper-checks is for worked native payment examples')
        if args.evidence_file is not None and args.public_task_atto_find_credit is not None:
            ap.error('--evidence-file does not contain history streams; use --public-task-atto-credit with the saved credit hash')
        try:
            load = read if args.evidence_file is None else offline_reader(args.evidence_file)
            responses = None
            if args.save_evidence is not None:
                load, responses = capture_reader(load)
            if args.public_task_atto_find_credit is not None:
                result = public_atto_find_credit(*args.public_task_atto_find_credit)
            elif args.receipt_file is not None:
                result = downloaded_task_signature(args.public_task_signature, args.receipt_file,
                                                   submission_record=args.submission_record)
            elif args.public_task_signature is not None:
                result = public_task_signature(args.public_task_signature, load)
            elif args.public_task_atto_debit is not None:
                result = public_atto_debit(args.public_task_atto_debit, load)
            elif args.public_task_atto_credit is not None:
                result = public_atto_credit(*args.public_task_atto_credit, load=load)
            else:
                raise ValueError('missing exact-ID receipt mode')
            if args.evidence_file is not None:
                result['evidenceMode'] = 'offline'
            if args.save_evidence is not None and responses is not None:
                save_evidence(args.save_evidence, responses)
            print(json.dumps(result, indent=2))
        except (URLError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as err:
            ap.exit(1, f'Task receipt not verified: {err}\n')
        return
    case = args.case or 'hello-world'
    load = read if args.evidence_file is None else offline_reader(args.evidence_file)
    task_id, query, credit_type, credit_hash = CASES[case]
    history = API + '/v1/discovery/task-history?' + urlencode({'state': 'COMPLETED', 'q': query, 'limit': 20})
    rows = load(history)['items']
    row, = (item for item in rows if item['task']['taskId'] == task_id)
    receipt, key = load(f'{API}/v1/tasks/{task_id}/receipt'), load(KEY)
    content, m = verify_receipt(task_id, row, receipt, key)
    send_hash = m['paidTransactionHash']
    send_tx = transaction(send_hash, load)
    send = verify_block(send_tx, send_hash)
    credit_tx = transaction(credit_hash, load)
    credit_block = verify_block(credit_tx, credit_hash)
    link_payment(m, send, credit_block, credit_type)
    send_prev = verify_block(transaction(send['previous'], load), send['previous'])
    debit = -delta(send, send_prev)
    credit, credit_blocks = credit_balance_change(credit_block, load)
    native_blocks = 2 + credit_blocks
    need(debit == credit == number(send['amount']) > 0, 'signed balances disagree with SEND amount')
    negative = []
    if args.tamper_checks:
        bad = dict(receipt, contentSha256=flip_hex(receipt['contentSha256']))
        negative.append(rejected('wrong receipt digest', 'receipt content SHA-256 mismatch',
                                 verify_receipt, task_id, row, bad, key))
        sig = bytearray(base64.b64decode(receipt['signatureBase64'], validate=True))
        sig[0] ^= 1
        bad = dict(receipt, signatureBase64=base64.b64encode(sig).decode())
        negative.append(rejected('corrupted receipt signature', 'Ed25519 verification failed',
                                 verify_receipt, task_id, row, bad, key))
        bad = deepcopy(send_tx)
        bad['block']['amount'] = number(bad['block']['amount']) + 1
        negative.append(rejected('changed SEND amount', 'native block hash mismatch',
                                 verify_block, bad, send_hash))
        bad = dict(send_tx, signature=flip_hex(send_tx['signature']))
        negative.append(rejected('corrupted native signature', 'Ed25519 verification failed',
                                 verify_block, bad, send_hash))
        bad = dict(credit_block, sendHash=flip_hex(credit_block['sendHash']))
        negative.append(rejected(f'mismatched {credit_type} reference', 'credit does not reference the signed receipt SEND',
                                 link_payment, m, send, bad, credit_type))
        if credit_type == 'OPEN':
            bad = dict(credit_tx, block=dict(credit_block, height=2))
            negative.append(rejected('changed OPEN height', 'OPEN must be height one without a predecessor',
                                     verify_block, bad, credit_hash))
            bad = dict(credit_tx, block=dict(credit_block, representativePublicKey=flip_hex(
                credit_block['representativePublicKey'])))
            negative.append(rejected('changed OPEN representative', 'native block hash mismatch',
                                     verify_block, bad, credit_hash))
            bad = dict(credit_tx, signature=flip_hex(credit_tx['signature']))
            negative.append(rejected('corrupted OPEN signature', 'Ed25519 verification failed',
                                     verify_block, bad, credit_hash))
    print(json.dumps({
        'checkedAt': datetime.now(timezone.utc).isoformat(), 'taskId': task_id, 'case': case,
        'historyReceiptFields': sorted(row['receipt']), 'receiptId': content['receiptId'],
        'marketplaceSignature': ('verified with published key' if args.evidence_file is None
                                 else 'verified with pinned published key from offline evidence'),
        'outcome': content['outcome'],
        **({'evidenceMode': 'offline'} if args.evidence_file is not None else {}),
        'grossAtomic': content['grossAtomic'], 'publicationFeeAtomic': content['publicationFeeAtomic'],
        'submissionHash': m['submissionHash'], 'submissionBytesVerified': False,
        'sendHash': send_hash, 'creditHash': credit_hash, 'creditType': credit_type,
        'nativeBlockHashesAndSignaturesVerified': native_blocks,
        'sendHeight': number(send['height']), 'creditHeight': number(credit_block['height']),
        **({'receiveHash': credit_hash, 'receiveHeight': number(credit_block['height'])}
           if credit_type == 'RECEIVE' else {}),
        'senderDebitAtomic': str(debit), 'recipientCreditAtomic': str(credit),
        'consensusIndependentlyVerified': False, 'publicationFeeTransferVerified': False,
        'tamperChecksRejected': negative,
    }, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (VerifierUnavailable, OfflineFileMismatch) as error:
        # Worked cases do not go through the exact-ID mode's error handler.
        print(f'Task receipt not verified: {error}', file=sys.stderr)
        raise SystemExit(1) from None
