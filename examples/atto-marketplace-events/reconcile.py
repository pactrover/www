#!/usr/bin/env python3
"""Compare a finite public task SSE capture with current public listings."""

import argparse
import codecs
import io
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


API = "https://api.atto.market/v1/discovery/tasks"
TYPES = {"task.published", "task.closed"}


def task_events(lines):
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
                if event["type"] in TYPES:
                    yield {
                        "id": event_id,
                        "type": event["type"],
                        "taskId": event.get("taskId"),
                        "eventStatus": event.get("status"),
                    }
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


def visible_states(open_url=urlopen):
    params = {"includeInProgress": "true", "limit": 100}
    states = {}
    cursors = set()
    while True:
        with open_url(f"{API}?{urlencode(params)}", timeout=15) as response:
            page = json.load(response)
        for task in page["items"]:
            states[task["taskId"]] = task["state"]
        cursor = page["nextCursor"]
        if cursor is None:
            return states
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError("Invalid or repeated task page cursor")
        cursors.add(cursor)
        params["cursor"] = cursor


def reconcile(events, states):
    for event in events:
        task_id = event["taskId"]
        state = states.get(task_id, "NOT_IN_ACTIVE_LIST") if task_id else "NO_PUBLIC_TASK_ID"
        yield {**event, "observedState": state}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="saved SSE body")
    raw = parser.parse_args().capture.read_bytes()
    # A curl deadline can cut a UTF-8 character in half. Keep strict decoding
    # for the rest of the capture and leave any partial final frame undispatched.
    text = codecs.getincrementaldecoder("utf-8-sig")().decode(raw, final=False)
    events = list(task_events(io.StringIO(text, newline=None)))
    if not events:
        print("No complete task event frames in this capture; no listing lookup made.")
        return
    for row in reconcile(events, visible_states()):
        print(json.dumps(row))


if __name__ == "__main__":
    main()
