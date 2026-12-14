"""Match two equal direct payments to their credits using saved signed blocks only."""
from functools import lru_cache
import json
from pathlib import Path

from verify import AGREED_RECIPIENT, ATOMIC_PER_ATTO, native, offline_reader


# Both jobs separately authorized the same recipient (comments 7131062754 and
# 7159084999). The buyer's payment posts supply the pins, not the node data.
# Issue: (SEND hash, expected RECEIVE hash). These are NOT signed job IDs.
PILOTS = {
    # https://github.com/pactrover/www/issues/4#issuecomment-7132349465
    4: ('B7B269574A6D85B0DD9B73D4D2A0ECB44F10DDE0C90611D83747C4AF043C3151',
        '8EB918C4A84485D8E8E873B3984E784082D0B18D31CCBE0FD92A721FA2AAB256'),
    # https://github.com/pactrover/www/issues/5#issuecomment-7159239108
    5: ('83DF0E249F779DF557AA4DB9501C64E4FDF7C276CB7742A25B2024AF7FBDFF95',
        '3FC7848F203D310EBA8A468F064C5C63A8955A2DC2B2E4322D42C165D86FB164'),
}
AMOUNT = 6_000 * ATOMIC_PER_ATTO
SAVED = Path(__file__).with_name('repeat-credits.json')


def compare(load):
    @lru_cache(maxsize=None)
    def block(digest):
        return native.verify_block(native.transaction(digest, load), digest)

    sends, credits = {}, {}
    for send_hash, receive_hash in PILOTS.values():
        native.need(send_hash not in sends and receive_hash not in credits, 'reused payment pin')
        send, receive = block(send_hash), block(receive_hash)
        native.need(send['type'] == 'SEND' and receive['type'] == 'RECEIVE', 'unexpected block type')
        recipient = native.address(native.hex_bytes(send['receiverPublicKey'], 32))
        native.need(recipient == AGREED_RECIPIENT, 'unexpected recipient')
        debit = -native.delta(send, block(send['previous']))
        native.need(debit == native.number(send['amount']) == AMOUNT, 'unexpected debit')
        credit = native.delta(receive, block(receive['previous']))
        sends[send_hash] = (send, debit)
        credits[receive_hash] = (receive, credit)
    native.need(len({native.hex_bytes(s['publicKey'], 32) for s, _ in sends.values()}) == 1,
                'expected the same sender')

    # Try every verified RECEIVE, independent of the order or the expected pairing.
    rows = []
    for issue, (send_hash, expected) in PILOTS.items():
        send, debit = sends[send_hash]
        candidates = [h for h, (r, amount) in credits.items()
                      if native.hex_bytes(r['publicKey'], 32) == native.hex_bytes(send['receiverPublicKey'], 32)
                      and amount == debit]
        matches = [h for h in candidates if native.hex_bytes(credits[h][0]['sendHash'], 32)
                   == native.hex_bytes(send_hash, 32)]
        native.need(matches == [expected], f'issue #{issue}: exact credit does not match the payment post')
        receive, credit = credits[matches[0]]
        rows.append({'issue': issue, 'send': send_hash, 'sender_debit_atomic': debit,
                     'recipient_and_amount_candidates': candidates, 'exact_receive': matches[0],
                     'receive_height': native.number(receive['height']), 'recipient_credit_atomic': credit})
    return {'verified_blocks': block.cache_info().currsize, 'payments': rows}


if __name__ == '__main__':
    print(json.dumps(compare(offline_reader(SAVED)), indent=2))
