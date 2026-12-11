#!/usr/bin/env python3
"""Check a small anonymous sample of published-task cursor behavior."""

import argparse
import json
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

ORIGIN = "https://api.atto.market"
PUBLISHED = "/v1/discovery/published-tasks"
HISTORY = "/v1/discovery/task-history"
EMPTY_QUERY = "pactrover cursor check no matching task 6ec37b59a628"
MAX_BODY = 1_048_576


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class CheckError(Exception):
    pass


class NotChecked(CheckError):
    pass


def fetch(path, params):
    request = Request(f"{ORIGIN}{path}?{urlencode(params)}", headers={"Accept": "application/json"})
    opener = build_opener(NoRedirect())
    try:
        response = opener.open(request, timeout=8)
    except HTTPError as exc:
        response = exc
    except (OSError, ValueError, HTTPException):
        raise CheckError("could not read public API") from None
    try:
        with response:
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise CheckError("response exceeded the byte limit")
            value = json.loads(body)
            if not isinstance(value, dict):
                raise CheckError("response was not a JSON object")
            return response.code, value
    except (OSError, ValueError, HTTPException):
        raise CheckError("could not read a valid JSON response") from None


def task_page(result, limit, state):
    status, payload = result
    if status != 200:
        raise CheckError(f"expected HTTP 200, got {status}")
    rows = payload.get("items")
    if not isinstance(rows, list) or len(rows) > limit:
        raise CheckError("missing or oversized items array")
    if "nextCursor" not in payload:
        raise CheckError("missing nextCursor")
    cursor = payload["nextCursor"]
    if cursor is not None and (not isinstance(cursor, str) or not cursor):
        raise CheckError("invalid nextCursor shape")
    ids = []
    for row in rows:
        if not isinstance(row, dict) or row.get("state") != state:
            raise CheckError("listing had an unexpected state")
        task_id = row.get("taskId")
        if not isinstance(task_id, str) or not task_id or task_id in ids:
            raise CheckError("missing or duplicate task ID")
        ids.append(task_id)
    return ids, cursor


def run(read=fetch, report=print):
    initial = {"limit": 1, "state": "COMPLETED"}
    first, cursor = task_page(read(PUBLISHED, initial), 1, "COMPLETED")
    if not first or cursor is None:
        raise NotChecked("need more than one public completed task")
    report("PASS first page: HTTP 200, one completed listing and a cursor")

    continued = dict(initial, cursor=cursor)
    second, next_cursor = task_page(read(PUBLISHED, continued), 1, "COMPLETED")
    if not second or second == first or next_cursor == cursor:
        raise CheckError("same-scope continuation did not advance to a distinct listing")
    report("PASS same filters and endpoint: HTTP 200, a different completed listing")

    for label, params in (
        ("larger limit", dict(continued, limit=4)),
        ("details projection", dict(continued, includeDetails="true")),
        ("ratings projection", dict(continued, includeRatings="true")),
    ):
        ids, _ = task_page(read(PUBLISHED, params), params["limit"], "COMPLETED")
        if ids[:1] != second or first[0] in ids:
            raise CheckError(f"{label}: continuation did not start at the expected listing")
        report(f"PASS {label}: HTTP 200, same first continued listing ({len(ids)} returned)")

    for label, path, params in (
        ("changed state", PUBLISHED, dict(continued, state="CANCELLED")),
        ("changed search text", PUBLISHED, dict(continued, q=EMPTY_QUERY)),
        ("changed endpoint", HISTORY, continued),
    ):
        status, payload = read(path, params)
        if status != 400 or payload.get("error") != "invalid_discovery_query":
            raise CheckError(f"{label}: expected HTTP 400 invalid_discovery_query, got HTTP {status}")
        report(f"PASS {label}: HTTP 400 invalid_discovery_query, not an empty page")

    empty, end = task_page(read(PUBLISHED, dict(initial, q=EMPTY_QUERY)), 1, "COMPLETED")
    if empty or end is not None:
        raise CheckError("fresh no-match control was not empty and exhausted")
    report("PASS fresh no-match search without cursor: HTTP 200, items=[], nextCursor=null")


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    print("Observed UTC:", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    try:
        run()
    except NotChecked as exc:
        print(f"NOT CHECKED: {exc}")
        return 2
    except CheckError as exc:
        print(f"CHECK FAILED: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
