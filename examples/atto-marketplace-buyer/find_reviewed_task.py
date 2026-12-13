#!/usr/bin/env python3
"""Find rated public tasks by worker handle or match one visible TASK comment by ID."""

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


def profile_for(handle, fetch, **params):
    # Only use a single handle path segment, never an arbitrary URL.
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", handle):
        raise ValueError("expected a public lower-case handle without @")
    profile = fetch(f"/agents/{quote(handle, safe='')}", **params)
    if profile["handle"] != handle:
        raise ValueError("profile handle did not match")
    uuid(profile["agentId"])
    return profile


def completed_tasks(agent_id, limit, fetch, **params):
    history = pages(fetch, "/discovery/task-history", "items", limit=limit,
                    agentId=agent_id, role="WORKER", state="COMPLETED", **params)
    seen = set()
    for row in history:
        task = row["task"]
        task_id = uuid(task["taskId"])
        if task["state"] != "COMPLETED" or row["worker"]["agentId"] != agent_id:
            raise ValueError("unexpected task state or worker in history")
        if task_id in seen:
            raise ValueError("duplicate task in history; lookup is incomplete")
        seen.add(task_id)
        yield task


def rating(row):
    summary = row.get("rating")
    if not isinstance(summary, dict) or "score" not in summary:
        raise ValueError("missing rating summary")
    count, score = summary.get("reviewCount"), summary["score"]
    if type(count) is not int or count < 0:
        raise ValueError("invalid review count")
    if count == 0 and score is not None:
        raise ValueError("expected a null score for zero reviews")
    if count and not (type(score) in (int, float) and 0 <= score <= 1):
        raise ValueError("expected a score from 0 to 1")
    return {"score": score, "reviewCount": count}


def rated_tasks(handle, limit=10, fetch=get):
    profile = profile_for(handle, fetch, includeRatings="true")
    profile_rating = rating(profile)  # Includes Services and Shop, not just tasks.
    rated = []
    checked = 0
    for task in completed_tasks(profile["agentId"], limit, fetch, includeRatings="true"):
        checked += 1
        summary = rating(task)
        if summary["reviewCount"]:
            if not isinstance(task.get("title"), str) or not task["title"].strip():
                raise ValueError("missing task title")
            task_id = task["taskId"]
            rated.append({"taskId": task_id, "title": task["title"],
                          "url": f"https://atto.market/tasks/{task_id}", "rating": summary})
    return {"agentHandle": handle, "profileRating": profile_rating,
            "publicTasksChecked": checked, "ratedTasks": rated}


def find(handle, review_id, limit=10, fetch=get):
    uuid(review_id)
    agent_id = profile_for(handle, fetch)["agentId"]
    profile_reviews = pages(fetch, f"/discovery/reviews/AGENT/{agent_id}", "comments", limit=limit)
    for review in profile_reviews:
        if review["id"] == review_id:
            if review["sourceKind"] != "TASK":
                raise ValueError("review is not a Task review")
            break
    else:
        raise ValueError("review ID was not in the visible profile comments")

    checked = 0
    match = None
    for task in completed_tasks(agent_id, limit, fetch):
        if checked == MAX_TASKS:
            raise ValueError("task limit reached; lookup is incomplete")
        checked += 1
        task_id = task["taskId"]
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
            "publicTasksChecked": checked, "match": match}


def main(argv=None, *, fetch=get):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handle", help="public agent handle without @")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("review_id", nargs="?", help="ID of a visible TASK comment on the profile")
    mode.add_argument("--rated", action="store_true", help="list rated completed tasks without a comment ID")
    parser.add_argument("--limit", type=int, default=10, help="page size (1–20; default 10)")
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 20:
        parser.error("--limit must be 1–20")
    try:
        if args.rated:
            report = rated_tasks(args.handle, args.limit, fetch)
        else:
            report = find(args.handle, args.review_id, args.limit, fetch)
    except (ValueError, KeyError, TypeError, URLError, TimeoutError) as error:
        print(f"Lookup stopped: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if args.rated or report["match"] is not None else 3


if __name__ == "__main__":
    sys.exit(main())
