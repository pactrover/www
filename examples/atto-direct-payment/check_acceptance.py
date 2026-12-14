"""Compare delivery and buyer acceptance in four public comments on the NovaCraft pilot."""
import argparse
import hashlib
import json
from pathlib import Path

import verify
from verify import native


ISSUE = 'https://api.github.com/repos/pactrover/www/issues/1'
THREAD = 'https://github.com/pactrover/www/issues/1'
REPORT_LINK = (f'https://github.com/z121245017-ai/novacraft-samples/blob/{verify.REPORT_COMMIT}'
               '/pactrover-pilot/2026-11-24-atto-nano-boundary-pilot.md')
WORKER = ('z121245017-ai', 360256180)
BUYER = ('pactrover', 329246295)
TERMS, START, DELIVERY, DECISION = 7120527190, 7120766319, 7121090554, 7121740786
# Manually reviewed November 24 posts. Hash the raw Markdown body as UTF-8,
# not the JSON envelope, rendered HTML or a whitespace-normalized string.
PINS = {
    TERMS: (WORKER, '02:50:25', '37ddec8647533de866093c17537bec44c637c736c823e6d5c7e2b272e83a900b'),
    START: (BUYER, '03:05:45', '0b417a73022fade5ffdc91040badc044fbdc3402b82c88410b81b6a6281b5eee'),
    DELIVERY: (WORKER, '03:26:26', '973016bc2d20c1bd719bc45d5f4823f2b9c5c8c58d4b5e6250b8ad1a1733bcb0'),
    DECISION: (BUYER, '04:08:17', '5cd6c3575f15e62e70d67a9b3d6c485abe88e3c127fcb92b602266b3cee2e83c'),
}


def checked_bodies(rows):
    native.need(isinstance(rows, list), 'expected a GitHub comment array')
    bodies = {}
    for row in rows:
        native.need(isinstance(row, dict) and type(row.get('id')) is int, 'invalid comment ID')
        key = row['id']
        if key not in PINS:
            continue
        author, clock, digest = PINS[key]
        native.need(key not in bodies, f'duplicate comment {key}')
        native.need(row.get('issue_url') == ISSUE and row.get('html_url') == f'{THREAD}#issuecomment-{key}',
                    f'wrong thread or permalink for {key}')
        user = row.get('user')
        native.need(isinstance(user, dict) and type(user.get('id')) is int
                    and (user.get('login'), user['id']) == author, f'wrong author for {key}')
        native.need(row.get('created_at') == f'2026-11-24T{clock}Z', f'wrong timestamp for {key}')
        body = row.get('body')
        native.need(isinstance(body, str) and hashlib.sha256(body.encode('utf-8')).hexdigest() == digest,
                    f'changed or missing body for {key}')
        bodies[key] = body
    # An incomplete fetch is an error, never the deliberately withheld view.
    native.need(bodies.keys() == PINS.keys(), 'missing one or more pilot comments')
    return bodies


def view(bodies, digest):
    delivery = bodies[DELIVERY]
    native.need(REPORT_LINK in delivery and digest in delivery, 'delivery does not name this report and digest')
    decision = bodies.get(DECISION)
    if decision is not None:
        native.need('Pactrover accepts the six-row Atto/Nano pilot.' in decision and REPORT_LINK in decision,
                    'decision does not accept this report')
    return {
        'thread': THREAD,
        'report_sha256': digest,
        'worker_says_i_accept': 'I accept' in bodies[TERMS],
        'start_authorization': START,
        'delivery': DELIVERY,
        'decision_comment': DECISION if decision is not None else None,
        'buyer_decision': 'accepted' if decision is not None else 'not_observed',
    }


def compare(rows, report):
    bodies = checked_bodies(rows)
    digest = verify.check_report(report)
    return {
        'without_decision': view({k: v for k, v in bodies.items() if k != DECISION}, digest),
        'all_four': view(bodies, digest),
        'payment_checked': False,
    }


def read_file(path, limit):
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    native.need(len(data) <= limit, 'oversized local input')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', nargs=2, type=Path, metavar=('COMMENTS_JSON', 'REPORT_MD'),
                        help='use a saved GitHub comment array and raw report; no network')
    args = parser.parse_args()
    try:
        if args.offline:
            comments, report = args.offline
            rows = native.parse(read_file(comments, native.MAX_JSON_BYTES))
            data = read_file(report, verify.REPORT_LIMIT)
        else:
            rows = native.read(f'{ISSUE}/comments')
            data = verify.fetch_report()
        result = compare(rows, data)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Comparison incomplete: {error}\n')
    print(json.dumps(dict(source='offline' if args.offline else 'github', **result), indent=2))


if __name__ == '__main__':
    main()
