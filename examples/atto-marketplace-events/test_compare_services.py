from datetime import datetime, timezone
import io
import json
import unittest
from urllib.parse import parse_qs, urlsplit

from compare_services import compare, open_catalog
from reconcile import captured_frames
from test_reconcile import frame

ATTO = "fcab5b4c-9414-4c14-ae2a-725c08a9ef39"
XNO = "4ca31ef3-0af3-44ae-ba40-c3ecdcaeed3c"
OLD = "2bb1c46c-bcc3-4f66-8f8f-e3d6a1357150"
CHECKED_AT = datetime(2026, 12, 6, 18, 7, tzinfo=timezone.utc)


class ServiceReplayTests(unittest.TestCase):
    def test_catalog_is_baseline_even_when_no_publish_frame_exists(self):
        data = (frame("3", "service.listing.published", {"listingId": ATTO})
                + frame("4", "service.listing.published", {"listingId": OLD})
                + frame("5", "service.listing.closed", {})
                + frame("6", "service.listing.closed", {"listingId": ATTO})
                + frame("7", "task.published", {"taskId": XNO})
                + frame("8", "service.listing.published", {"listingId": XNO}).rstrip())
        report = compare(captured_frames(data.encode()), {ATTO: "ATTO", XNO: "XNO"}, 2, CHECKED_AT)
        self.assertEqual(report, {
            "catalogCheckedAt": "2026-12-06T18:07:00+00:00",
            "catalogPages": 2,
            "completeServiceFrames": 4,
            "framesWithoutPublicListingId": 1,
            "publishedIdsNotInOpenCatalog": [OLD],
            "closedIdsStillInOpenCatalog": [ATTO],
            "byAsset": {
                "ATTO": {"openInCatalog": 1, "openWithPublishFrame": 1, "openWithoutPublishFrame": []},
                "XNO": {"openInCatalog": 1, "openWithPublishFrame": 0, "openWithoutPublishFrame": [XNO]},
            },
        })

    def test_empty_capture_does_not_make_catalog_empty(self):
        report = compare(captured_frames(b":heartbeat\n\n"), {ATTO: "ATTO"}, 1, CHECKED_AT)
        self.assertEqual(report["completeServiceFrames"], 0)
        self.assertEqual(report["byAsset"]["ATTO"]["openWithoutPublishFrame"], [ATTO])

    def test_catalog_follows_opaque_cursor_and_deduplicates(self):
        atto = {"id": ATTO, "asset": "ATTO", "status": "OPEN"}
        xno = {"id": XNO, "asset": "XNO", "status": "OPEN"}
        pages = iter([
            {"items": [atto], "nextCursor": "a+= b"},
            {"items": [atto, xno], "nextCursor": None},
        ])
        queries = []

        def open_url(url, *, timeout):
            queries.append(parse_qs(urlsplit(url).query))
            return io.StringIO(json.dumps(next(pages)))

        self.assertEqual(open_catalog(2, open_url=open_url), ({ATTO: "ATTO", XNO: "XNO"}, 2))
        self.assertEqual(queries, [{"limit": ["2"]}, {"limit": ["2"], "cursor": ["a+= b"]}])

    def test_repeated_cursor_does_not_produce_a_comparison(self):
        def open_url(url, *, timeout):
            return io.StringIO('{"items":[],"nextCursor":"repeated"}')

        with self.assertRaisesRegex(ValueError, "repeated"):
            open_catalog(2, open_url=open_url)

    def test_page_cap_does_not_report_partial_catalog_as_complete(self):
        calls = []

        def open_url(url, *, timeout):
            calls.append(url)
            return io.StringIO(json.dumps({"items": [], "nextCursor": f"next-{len(calls)}"}))

        with self.assertRaisesRegex(ValueError, "100-page cap"):
            open_catalog(2, open_url=open_url)
        self.assertEqual(len(calls), 100)

    def test_bad_public_listing_id_is_not_normalized(self):
        data = frame("3", "service.listing.published", {"listingId": ATTO.upper()}).encode()
        with self.assertRaisesRegex(ValueError, "Invalid service listing ID"):
            compare(captured_frames(data), {}, 1, CHECKED_AT)


if __name__ == "__main__":
    unittest.main()
