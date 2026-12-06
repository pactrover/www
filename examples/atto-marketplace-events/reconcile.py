#!/usr/bin/env python3
"""Compare a finite public task SSE capture with current public listings."""

import argparse
import codecs
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import urlopen


API = "https://api.atto.market/v1/discovery/tasks"
TYPES = {"task.published", "task.closed"}
CUTOFF = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})"
                    r"(?:\.([0-9]+))?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])")


def marketplace_frames(lines):
    fields = {}
    data = []
    previous_id = 0
    for line in lines:
        line = line.rstrip("\r\n")
        if not line:
            if fields.get("event") == "marketplace" and data:
                event = json.loads("\n".join(data))
                event_id = fields.get("id", "")
                if not event_id.isascii() or not event_id.isdecimal():
                    raise ValueError(f"Invalid event ID: {event_id!r}")
                if event["id"] != event_id or int(event_id) <= previous_id:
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
                fields[name] = value
    # No final empty line means the bounded capture ended mid-frame.


def captured_frames(raw):
    # A curl deadline can cut a UTF-8 character in half. Keep strict decoding
    # for the rest of the capture and leave any partial final frame undispatched.
    text = codecs.getincrementaldecoder("utf-8-sig")().decode(raw, final=False)
    return marketplace_frames(io.StringIO(text, newline=None))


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


def reconcile(events, listings, checked_at):
    for event in events:
        task_id = event["taskId"]
        listing = listings.get(task_id) if task_id else None
        if listing is None:
            state = "NOT_IN_ACTIVE_LIST" if task_id else "NO_PUBLIC_TASK_ID"
        else:
            state = listing["state"]
        row = {**event, "observedState": state,
               "applicationWindow": application_window(listing, checked_at),
               "checkedAt": checked_at.isoformat()}
        if listing is not None and "applicationClosesAt" in listing:
            row["applicationClosesAt"] = listing["applicationClosesAt"]
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="saved SSE body")
    raw = parser.parse_args().capture.read_bytes()
    events = list(task_rows(captured_frames(raw)))
    if not events:
        print("No complete task event frames in this capture; no listing lookup made.")
        return
    listings = visible_listings()
    for row in reconcile(events, listings, datetime.now(timezone.utc)):
        print(json.dumps(row))


if __name__ == "__main__":
    main()
