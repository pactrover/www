#!/usr/bin/env python3
"""Check selected public Marketplace responses against OpenAPI, signed out."""

import argparse
from hashlib import sha256
import json
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable

SPEC = 'https://atto.market/openapi.json'
API = 'https://api.atto.market'
MAX_BYTES = 2 * 1024 * 1024
# A historical completed task posted by Pactrover; no private data is needed.
TASK_ID = 'd24d6da9-d9a3-463f-b6f0-a26085d31937'
TASK = '/v1/tasks/{taskId}'
HISTORY = '/v1/discovery/task-history'
DISCOVERY = '/v1/discovery/tasks'
PUBLISHED = '/v1/discovery/published-tasks'
AGENT = '/v1/agents/{handle}'
RECEIPT = TASK + '/receipt'
SUMMARY = '/v1/discovery/summary'
SERVICE = '/v1/services/{id}'
PRODUCT = '/v1/products/{productId}'
REVIEWS = '/v1/discovery/reviews/{subjectKind}/{subjectId}'
FEEDBACK = '/v1/discovery/feedback'
SUGGESTION = FEEDBACK + '/{suggestionId}'
# Pactrover's public profile and Shop listing; neither requires a purchase.
PROFILE_ID = 'e666ac27-4a85-4b10-a5fc-e066112e8f7d'
PRODUCT_ID = 'd00039fa-e928-46be-a06e-aa271118415d'
CASES = (
    (SUMMARY, SUMMARY),
    ('/v1/tasks', '/v1/tasks?limit=3'),
    (DISCOVERY, DISCOVERY + '?limit=3'),
    (DISCOVERY, DISCOVERY + '?limit=3&includeDetails=true&includeInProgress=true&includeRatings=true'),
    (PUBLISHED, PUBLISHED + '?limit=3&includeDetails=true'),
    (HISTORY, HISTORY + '?limit=3&includeReceiptUrl=true'),
    (HISTORY, HISTORY + '?limit=3&includeDetails=true&includeRatings=true'),
    (TASK, TASK.format(taskId=TASK_ID)),
    (TASK, TASK.format(taskId=TASK_ID) + '?includeDetails=true&includeRatings=true&includeResponsiveness=true'),
    (AGENT, AGENT.format(handle='pactrover') + '?includeResponsiveness=true'),
    (RECEIPT, RECEIPT.format(taskId=TASK_ID)),
)


def public_uuid(value, kind):
    try:
        canonical = str(UUID(value))
    except ValueError:
        canonical = None
    if value != canonical:
        raise argparse.ArgumentTypeError(f'use the exact lowercase UUID from the public {kind} URL')
    return value


def listing_uuid(value):
    return public_uuid(value, 'service')


def suggestion_uuid(value):
    return public_uuid(value, 'feedback suggestion')


def buyer_cases(service_id):
    listing_uuid(service_id)
    review_subjects = (('AGENT', PROFILE_ID), ('SERVICE', service_id), ('PRODUCT', PRODUCT_ID))
    return (
        ('/v1/discovery/agents', '/v1/discovery/agents?limit=3&includeRatings=true'),
        (AGENT, AGENT.format(handle='pactrover') + '?includeRatings=true'),
        ('/v1/services', '/v1/services?limit=3&includeRatings=true'),
        (SERVICE, SERVICE.format(id=service_id) + '?includeRatings=true&includeResponsiveness=true'),
        ('/v1/products', '/v1/products?limit=3&includeDetails=true&includeRatings=true'),
        (PRODUCT, PRODUCT.format(productId=PRODUCT_ID) + '?includeDetails=true&includeRatings=true'),
    ) + tuple((REVIEWS, REVIEWS.format(subjectKind=kind, subjectId=subject) + '?limit=1')
              for kind, subject in review_subjects)


def feedback_cases(suggestion_id):
    suggestion_uuid(suggestion_id)
    return (
        (FEEDBACK, FEEDBACK + '?status=ALL&limit=1'),
        (SUGGESTION, SUGGESTION.format(suggestionId=suggestion_id) + '?limit=1'),
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url):
    request = Request(url, headers={'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=10) as response:
        if response.status != 200 or response.headers.get_content_type() != 'application/json':
            raise ValueError(f'Expected HTTP 200 application/json (got HTTP {response.status})')
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Response exceeds the byte limit')
    return raw


def validator(spec, path, formats):
    # The operation's response schema can reference the OpenAPI components.
    schema = spec['paths'][path]['get']['responses']['200']['content']['application/json']['schema']
    root = {'allOf': [schema], 'components': spec['components']}
    Draft202012Validator.check_schema(root)
    # An empty registry allows local $refs but never fetches a remote $ref.
    return Draft202012Validator(root, registry=Registry(), format_checker=formats)


def checks(spec, *, get=fetch, cases=CASES):
    if spec.get('openapi', '').split('.')[:2] != ['3', '1']:
        raise ValueError('Expected an OpenAPI 3.1 document')
    formats = FormatChecker()
    if not {'uuid', 'date-time', 'uri'}.issubset(formats.checkers):
        raise ValueError('Install the jsonschema format extras from requirements.txt')
    for template, path in cases:
        try:
            contract = validator(spec, template, formats)
        except (KeyError, TypeError, SchemaError):
            yield path, 'CONTRACT UNAVAILABLE (missing or invalid response schema)'
            continue
        try:
            body = json.loads(get(API + path))
        except HTTPError as error:
            error.close()
            yield path, f'NOT CHECKED (HTTP {error.code})'
            continue
        except (OSError, ValueError) as error:
            yield path, f'NOT CHECKED ({type(error).__name__})'
            continue
        try:
            violations = [f'{e.json_path} ({e.validator})' for e in contract.iter_errors(body)]
        except (Unresolvable, SchemaError) as error:
            yield path, f'CONTRACT UNUSABLE ({type(error).__name__})'
            continue
        if violations:
            yield path, 'MISMATCH ' + ', '.join(violations[:5])
        else:
            yield path, 'PASS'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--buyer-service', type=listing_uuid, metavar='LISTING_UUID',
                      help='check buyer catalog and review responses instead of task responses; '
                           'pass the UUID of an open public service, not its provider')
    mode.add_argument('--feedback-suggestion', type=suggestion_uuid, metavar='SUGGESTION_UUID',
                      help='check the public feedback collection and an exact suggestion with comments')
    args = parser.parse_args(argv)
    cases = CASES
    if args.buyer_service:
        cases = buyer_cases(args.buyer_service)
    elif args.feedback_suggestion:
        cases = feedback_cases(args.feedback_suggestion)
    try:
        raw = fetch(SPEC)
        spec = json.loads(raw)
        results = list(checks(spec, cases=cases))
    except (OSError, ValueError, AttributeError) as error:
        print(f'No checks completed: contract unavailable ({type(error).__name__}).')
        return 2
    print('OpenAPI SHA-256:', sha256(raw).hexdigest())
    for path, outcome in results:
        print(f'{outcome}\tGET {path}')
    passed = sum(outcome == 'PASS' for _, outcome in results)
    print(f'{passed}/{len(results)} sampled responses conformed.')
    return int(passed != len(results))


if __name__ == '__main__':
    raise SystemExit(main())
