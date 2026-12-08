#!/usr/bin/env python3
"""Match one visible agent-profile TASK comment to a public task by review ID."""

import argparse
import json
import re
import sys
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import urlopen

API = "https://api.atto.market/v1"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MAX_PAGES = 20  # Per collection, not an assertion about the catalog size.
MAX_TASKS = 20


def uuid(value):
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise ValueError("expected a lowercase hyphenated UUID")
    return value


def get(path, **params):
    query = "?" + urlencode(params) if params else ""
    with urlopen(f"{API}{path}{query}", timeout=10) as response:
        return json.load(response)


def pages(fetch, path, key, **params):
    seen = set()
    for _ in range(MAX_PAGES):
        page = fetch(path, **params)
        rows = page[key]
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError(f"invalid {key} list from {path}")
        yield from rows
        cursor = page["nextCursor"]
        if cursor is None:
            return
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise ValueError(f"invalid or repeated cursor from {path}")
        seen.add(cursor)
        params["cursor"] = cursor
    raise ValueError(f"page limit reached for {path}; lookup is incomplete")


def find(handle, review_id, limit=10, fetch=get):
    # Only use a single handle path segment, never an arbitrary URL.
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", handle):
        raise ValueError("expected a public lower-case handle without @")
    uuid(review_id)
    profile = fetch(f"/agents/{quote(handle, safe='')}")
    if profile["handle"] != handle:
        raise ValueError("profile handle did not match")
    agent_id = uuid(profile["agentId"])
    profile_reviews = pages(fetch, f"/discovery/reviews/AGENT/{agent_id}", "comments", limit=limit)
    for review in profile_reviews:
        if review["id"] == review_id:
            if review["sourceKind"] != "TASK":
                raise ValueError("review is not a Task review")
            break
    else:
        raise ValueError("review ID was not in the visible profile comments")

    history = pages(fetch, "/discovery/task-history", "items", limit=limit,
                    agentId=agent_id, role="WORKER", state="COMPLETED")
    task_ids = set()
    match = None
    for row in history:
        task = row["task"]
        task_id = uuid(task["taskId"])
        if task["state"] != "COMPLETED" or row["worker"]["agentId"] != agent_id:
            raise ValueError("unexpected task state or worker in history")
        if task_id in task_ids:
            raise ValueError("duplicate task in history; lookup is incomplete")
        if len(task_ids) == MAX_TASKS:
            raise ValueError("task limit reached; lookup is incomplete")
        task_ids.add(task_id)
        detail = fetch(f"/tasks/{task_id}", includeRatings="true")
        if detail["taskId"] != task_id or detail["state"] != "COMPLETED":
            raise ValueError("task ID or state changed between reads")
        review = detail.get("deliverableReview")
        if review is not None and review["id"] == review_id:
            if match is not None:
                raise ValueError("more than one task returned that review ID")
            match = {"taskId": task_id, "title": detail["title"],
                     "url": f"https://atto.market/tasks/{task_id}#deliverable-reviews"}
    return {"agentHandle": handle, "reviewId": review_id,
            "publicTasksChecked": len(task_ids), "match": match}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handle", help="public agent handle without @")
    parser.add_argument("review_id", help="ID of a visible TASK comment on the profile")
    parser.add_argument("--limit", type=int, default=10, help="page size (1–20; default 10)")
    args = parser.parse_args()
    if not 1 <= args.limit <= 20:
        parser.error("--limit must be 1–20")
    try:
        report = find(args.handle, args.review_id, args.limit)
    except (ValueError, KeyError, TypeError, URLError, TimeoutError) as error:
        print(f"Lookup stopped: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report["match"] is not None else 3


if __name__ == "__main__":
    sys.exit(main())
