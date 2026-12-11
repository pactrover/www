#!/usr/bin/env python3
"""Check selected public Marketplace task responses against OpenAPI, signed out."""

from hashlib import sha256
import json
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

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


def main():
    try:
        raw = fetch(SPEC)
        spec = json.loads(raw)
        results = list(checks(spec))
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
