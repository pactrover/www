#!/usr/bin/env python3
"""Compare a bounded public Services SSE capture with the paged open catalog."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import UUID

from reconcile import captured_frames

API = "https://api.atto.market/v1/services"
ASSETS = ("ATTO", "XNO")
TYPES = {"service.listing.published", "service.listing.closed"}


def listing_id(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError(f"Invalid service listing ID: {value!r}")
    return value


def open_catalog(page_size, *, open_url=urlopen):
    params = {"limit": page_size}
    seen_cursors, listings = set(), {}
    for pages in range(1, 101):
        with open_url(f"{API}?{urlencode(params)}", timeout=12) as response:
            page = json.load(response)
        if not isinstance(page, dict) or not isinstance(page.get("items"), list) or "nextCursor" not in page:
            raise ValueError("Invalid Services page")
        for row in page["items"]:
            if not isinstance(row, dict) or row.get("status") != "OPEN" or row.get("asset") not in ASSETS:
                raise ValueError("Invalid public open Services row")
            ident = listing_id(row.get("id"))
            # A repeated ID during a live scan is not an extra listing.
            if ident in listings and listings[ident] != row["asset"]:
                raise ValueError("Service asset changed during the scan")
            listings[ident] = row["asset"]
        cursor = page["nextCursor"]
        if cursor is None:
            return listings, pages
        if not isinstance(cursor, str) or not cursor or cursor in seen_cursors:
            raise ValueError("Invalid or repeated Services cursor")
        seen_cursors.add(cursor)
        params["cursor"] = cursor
    raise ValueError("Services scan reached the 100-page cap before completion")


def compare(frames, listings, pages, checked_at):
    published, closed = set(), set()
    count = unidentified = 0
    for event in frames:
        event_type = event["type"]
        if event_type not in TYPES:
            continue
        count += 1
        ident = event.get("listingId")
        if ident is None:
            unidentified += 1
        else:
            (published if event_type == "service.listing.published" else closed).add(listing_id(ident))

    by_asset = {}
    for asset in ASSETS:
        current = {ident for ident, listed_asset in listings.items() if listed_asset == asset}
        by_asset[asset] = {
            "openInCatalog": len(current),
            "openWithPublishFrame": len(current & published),
            "openWithoutPublishFrame": sorted(current - published),
        }
    return {
        "catalogCheckedAt": checked_at.isoformat(),
        "catalogPages": pages,
        "completeServiceFrames": count,
        "framesWithoutPublicListingId": unidentified,
        "publishedIdsNotInOpenCatalog": sorted(published - listings.keys()),
        "closedIdsStillInOpenCatalog": sorted(closed & listings.keys()),
        "byAsset": by_asset,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="saved public Services SSE body")
    parser.add_argument("--page-size", type=int, default=50, choices=range(1, 101), metavar="1–100")
    args = parser.parse_args(argv)
    try:
        frames = list(captured_frames(args.capture.read_bytes()))
        listings, pages = open_catalog(args.page_size)
        report = compare(frames, listings, pages, datetime.now(timezone.utc))
    except (OSError, URLError, ValueError, TypeError, KeyError) as exc:
        print(f"Services comparison failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
