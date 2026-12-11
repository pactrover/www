#!/usr/bin/env python3
"""Compare a finite public task SSE capture with current public listings."""

import argparse
import codecs
from datetime import datetime, timezone
from http.client import HTTPException
import io
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener, urlopen
from uuid import UUID


API = "https://api.atto.market/v1/discovery/tasks"
TASK_API = "https://api.atto.market/v1/tasks/"
TYPES = {"task.published", "task.closed"}
TASK_STATES = ("OPEN", "IN_PROGRESS", "COMPLETED", "CANCELLED", "EXPIRED")
MAX_DETAIL_LOOKUPS = 20
MAX_DETAIL_BYTES = 1024 * 1024
CUTOFF = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})"
                    r"(?:\.([0-9]+))?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])")


def marketplace_frames(lines, *, strict=False):
    fields = {}
    data = []
    previous_id = 0
    for line in lines:
        line = line.rstrip("\r\n")
        if not line:
            if strict:
                if fields.get("event") == "marketplace" and not data:
                    raise ValueError("Complete Marketplace frame missing data")
                if fields.get("event") != "marketplace" and ("id" in fields or data):
                    raise ValueError("Complete discovery frame has an unexpected SSE event name")
            if fields.get("event") == "marketplace" and data:
                event = json.loads("\n".join(data))
                event_id = fields.get("id", "")
                if not event_id.isascii() or not event_id.isdecimal():
                    raise ValueError(f"Invalid event ID: {event_id!r}")
                if not isinstance(event, dict) or event.get("id") != event_id or int(event_id) <= previous_id:
                    raise ValueError(f"Inconsistent or out-of-order event ID: {event_id!r}")
                previous_id = int(event_id)
                yield event
            fields.clear()
            data.clear()
        elif not line.startswith(":"):
            name, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if name == "data":
                data.append(value)
            elif name in {"id", "event"}:
                if strict and name in fields:
                    raise ValueError(f"Duplicate SSE {name} field")
                fields[name] = value
    # No final empty line means the bounded capture ended mid-frame.


def captured_frames(raw, *, strict=False):
    # A curl deadline can cut a UTF-8 character in half. Keep strict decoding
    # for the rest of the capture and leave any partial final frame undispatched.
    text = codecs.getincrementaldecoder("utf-8-sig")().decode(raw, final=False)
    return marketplace_frames(io.StringIO(text, newline=None), strict=strict)


def task_rows(frames):
    for event in frames:
        if event["type"] in TYPES:
            yield {
                "id": event["id"],
                "type": event["type"],
                "taskId": event.get("taskId"),
                "eventStatus": event.get("status"),
            }


def task_events(lines):
    return task_rows(marketplace_frames(lines))


def visible_listings(open_url=urlopen):
    params = {"includeInProgress": "true", "limit": 100}
    listings = {}
    cursors = set()
    while True:
        with open_url(f"{API}?{urlencode(params)}", timeout=15) as response:
            page = json.load(response)
        for task in page["items"]:
            listings[task["taskId"]] = {"state": task["state"]}
            if "applicationClosesAt" in task:
                listings[task["taskId"]]["applicationClosesAt"] = task["applicationClosesAt"]
        cursor = page["nextCursor"]
        if cursor is None:
            return listings
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError("Invalid or repeated task page cursor")
        cursors.add(cursor)
        params["cursor"] = cursor


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def canonical_task_id(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def missing_details(events, listings, open_url=None):
    ids = {}
    for event in events:
        task_id = event["taskId"]
        if task_id is None:
            continue
        if not canonical_task_id(task_id):
            raise ValueError("Event has an invalid public task UUID")
        if task_id not in listings:
            ids[task_id] = None
    if len(ids) > MAX_DETAIL_LOOKUPS:
        raise ValueError(f"More than {MAX_DETAIL_LOOKUPS} missing task IDs; use a smaller capture")

    if open_url is None:
        open_url = build_opener(NoRedirect()).open
    for task_id in ids:
        try:
            with open_url(TASK_API + task_id, timeout=12) as response:
                if response.status != 200:
                    raise ValueError("Expected HTTP 200 from public task detail")
                body = response.read(MAX_DETAIL_BYTES + 1)
        except HTTPError as error:
            if error.code != 404:
                raise
            error.close()
            continue  # Unavailable to the public; do not infer a state.
        if len(body) > MAX_DETAIL_BYTES:
            raise ValueError("Public task detail exceeds size limit")
        task = json.loads(body)
        if (not isinstance(task, dict) or task.get("taskId") != task_id
                or task.get("state") not in TASK_STATES):
            raise ValueError("Public task detail has the wrong task ID or state")
        ids[task_id] = {key: task[key] for key in ("state", "applicationClosesAt") if key in task}
    return ids


def application_window(listing, checked_at):
    if listing is None:
        return "UNKNOWN"
    if listing["state"] != "OPEN":
        return "NOT_OPEN"
    if "applicationClosesAt" not in listing:
        return "UNKNOWN"  # An omitted field is not an explicit null.
    cutoff = listing["applicationClosesAt"]
    if cutoff is None:
        return "OPEN"
    match = CUTOFF.fullmatch(cutoff) if isinstance(cutoff, str) else None
    if match is None:
        return "UNKNOWN"
    seconds, fraction, offset = match.groups()
    fraction = fraction or ""
    offset = "+00:00" if offset == "Z" else offset
    try:
        closes_at = datetime.fromisoformat(f"{seconds}.{fraction[:6]:0<6}{offset}")
    except ValueError:
        return "UNKNOWN"
    # Preserve the exclusive boundary even if the API sends sub-microsecond precision.
    remainder = fraction[6:].strip("0")
    still_open = checked_at < closes_at or (checked_at == closes_at and remainder)
    return "OPEN" if still_open else "DEADLINE_REACHED"


def reconcile(events, listings, checked_at, details=None):
    for event in events:
        task_id = event["taskId"]
        listing = listings.get(task_id) if task_id else None
        detail_lookup = None
        if details is not None and task_id in details:
            listing = details[task_id]
            detail_lookup = "PUBLIC" if listing is not None else "NOT_PUBLIC"
        if listing is None:
            state = "NOT_IN_ACTIVE_LIST" if task_id else "NO_PUBLIC_TASK_ID"
        else:
            state = listing["state"]
        row = {**event, "observedState": state,
               "applicationWindow": application_window(listing, checked_at),
               "checkedAt": checked_at.isoformat()}
        if detail_lookup is not None:
            row["detailLookup"] = detail_lookup
        if listing is not None and "applicationClosesAt" in listing:
            row["applicationClosesAt"] = listing["applicationClosesAt"]
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="saved SSE body")
    parser.add_argument("--resolve-missing", action="store_true",
                        help="look up distinct task IDs missing from the active list via public detail")
    args = parser.parse_args()
    try:
        events = list(task_rows(captured_frames(args.capture.read_bytes())))
        if not events:
            print("No complete task event frames in this capture; no listing lookup made.")
            return
        listings = visible_listings()
        details = missing_details(events, listings) if args.resolve_missing else None
        rows = list(reconcile(events, listings, datetime.now(timezone.utc), details))
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"No reconciliation produced: {error}\n")
    for row in rows:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
