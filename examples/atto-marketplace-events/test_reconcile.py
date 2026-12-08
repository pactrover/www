from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from email.message import Message
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from reconcile import (MAX_DETAIL_LOOKUPS, TASK_API, application_window, main,
                       missing_details, reconcile, task_events, visible_listings)


CHECKED_AT = datetime(2026, 12, 9, 19, tzinfo=timezone.utc)
COMPLETED = "7a62f6fd-2f5b-4ef8-8626-380d2dfb0119"
CANCELLED = "ae394635-05ce-4134-b7e8-7b4ef2a48f93"
ABSENT = "00000000-0000-4000-8000-000000000001"
ACTIVE = "bbab0342-bc9c-4eae-bfed-acb0478fe2fd"


def frame(event_id, event_type, payload):
    body = {"id": event_id, "type": event_type, **payload}
    return f"event: marketplace\r\nid:{event_id}\r\ndata:{json.dumps(body, ensure_ascii=False)}\r\n\r\n"


class DetailResponse(io.BytesIO):
    status = 200


def detail_response(task_id, state):
    return DetailResponse(json.dumps({"taskId": task_id, "state": state}).encode())


class ReconcileTests(unittest.TestCase):
    def test_bounded_file_can_end_inside_a_utf8_character(self):
        complete = frame("10", "task.published", {"taskId": "a", "title": "à"})
        complete = complete.encode("utf-8-sig")
        cut = b'event: marketplace\nid:11\ndata:{"title":"\xe2\x82'
        output = io.StringIO()
        with TemporaryDirectory() as directory:
            capture = Path(directory) / "capture.sse"
            capture.write_bytes(complete + cut)
            with patch("sys.argv", ["reconcile.py", str(capture)]), \
                    patch("reconcile.visible_listings", return_value={
                        "a": {"state": "OPEN", "applicationClosesAt": None},
                    }) as lookup, \
                    patch("reconcile.datetime") as clock, \
                    redirect_stdout(output):
                clock.now.return_value = CHECKED_AT
                main()
        lookup.assert_called_once_with()
        clock.now.assert_called_once_with(timezone.utc)
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], [
            {"id": "10", "type": "task.published", "taskId": "a",
             "eventStatus": None, "observedState": "OPEN", "applicationWindow": "OPEN",
             "applicationClosesAt": None, "checkedAt": "2026-12-09T19:00:00+00:00"}
        ])

    def test_invalid_utf8_in_complete_frame_is_not_ignored(self):
        invalid = frame("10", "task.published", {"taskId": "a"}).encode("utf-8")
        invalid = invalid.replace(b'"a"', b'"\xff"')
        with TemporaryDirectory() as directory:
            capture = Path(directory) / "capture.sse"
            capture.write_bytes(invalid)
            with patch("sys.argv", ["reconcile.py", str(capture)]), \
                    patch("reconcile.visible_listings") as lookup, \
                    redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as failure:
                main()
        lookup.assert_not_called()
        self.assertEqual(failure.exception.code, 1)
        self.assertIn("utf-8", errors.getvalue())

    def test_heartbeat_multiline_and_incomplete_final_frame(self):
        data = (':heartbeat\n\nevent: marketplace\nid:10\n'
                'data:{"id":"10",\n'
                'data:"type":"task.published","taskId":"a"}\n\n'
                'event:marketplace\nid:11\ndata:{"incomplete":')
        self.assertEqual(list(task_events(io.StringIO(data))), [
            {"id": "10", "type": "task.published", "taskId": "a", "eventStatus": None}
        ])

    def test_close_event_distinguished_from_current_state_and_hidden_id(self):
        data = (frame("11", "task.published", {"taskId": "a"})
                + frame("12", "task.closed", {"taskId": "a", "status": "IN_PROGRESS"})
                + frame("13", "task.closed", {})
                + frame("15", "task.closed", {"taskId": "b", "status": "IN_PROGRESS"}))
        events = list(task_events(io.StringIO(data)))
        rows = list(reconcile(events, {"a": {"state": "IN_PROGRESS"}}, CHECKED_AT))
        self.assertEqual([x["observedState"] for x in rows],
                         ["IN_PROGRESS", "IN_PROGRESS", "NO_PUBLIC_TASK_ID", "NOT_IN_ACTIVE_LIST"])
        self.assertEqual([x["eventStatus"] for x in rows], [None, "IN_PROGRESS", None, "IN_PROGRESS"])
        self.assertEqual([x["applicationWindow"] for x in rows],
                         ["NOT_OPEN", "NOT_OPEN", "UNKNOWN", "UNKNOWN"])

    def test_exact_lookup_once_per_missing_id_keeps_event_status_separate(self):
        events = list(task_events(io.StringIO(
            frame("10", "task.published", {"taskId": CANCELLED})
            + frame("12", "task.closed", {"taskId": COMPLETED, "status": "IN_PROGRESS"})
            + frame("18", "task.published", {"taskId": ACTIVE})
            + frame("21", "task.closed", {"taskId": CANCELLED, "status": "CANCELLED"})
            + frame("22", "task.closed", {"taskId": ABSENT, "status": "COMPLETED"})
            + frame("23", "task.closed", {}))))
        listings = {ACTIVE: {"state": "OPEN", "applicationClosesAt": None}}
        calls = []

        def open_url(url, *, timeout):
            calls.append((url, timeout))
            task_id = url.removeprefix(TASK_API)
            if task_id == ABSENT:
                raise HTTPError(url, 404, "Not Found", Message(), None)
            return detail_response(task_id, {CANCELLED: "CANCELLED", COMPLETED: "COMPLETED"}[task_id])

        details = missing_details(events, listings, open_url)
        self.assertEqual(calls, [(TASK_API + task_id, 12) for task_id in (CANCELLED, COMPLETED, ABSENT)])
        rows = list(reconcile(events, listings, CHECKED_AT, details))
        self.assertEqual([row.get("detailLookup") for row in rows],
                         ["PUBLIC", "PUBLIC", None, "PUBLIC", "NOT_PUBLIC", None])
        self.assertEqual([row["observedState"] for row in rows],
                         ["CANCELLED", "COMPLETED", "OPEN", "CANCELLED", "NOT_IN_ACTIVE_LIST", "NO_PUBLIC_TASK_ID"])
        self.assertEqual([row["eventStatus"] for row in rows],
                         [None, "IN_PROGRESS", None, "CANCELLED", "COMPLETED", None])
        self.assertEqual([row["applicationWindow"] for row in rows],
                         ["NOT_OPEN", "NOT_OPEN", "OPEN", "NOT_OPEN", "UNKNOWN", "UNKNOWN"])

    def test_detail_rejects_malformed_id_and_over_budget_before_any_detail_get(self):
        with patch("reconcile.build_opener") as opener:
            for bad in (CANCELLED.upper(), "../receipts", False, ""):
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid public task UUID"):
                    missing_details([{"taskId": CANCELLED}, {"taskId": bad}], {})
            many = [{"taskId": str(UUID(int=i))} for i in range(MAX_DETAIL_LOOKUPS + 1)]
            with self.assertRaisesRegex(ValueError, "use a smaller capture"):
                missing_details(many, {})
        opener.assert_not_called()

    def test_detail_rejects_wrong_task_or_state(self):
        for task_id, state in ((COMPLETED, "CANCELLED"), (CANCELLED, "DRAFT")):
            with self.subTest(task_id=task_id, state=state), \
                    self.assertRaisesRegex(ValueError, "wrong task ID or state"):
                missing_details([{"taskId": CANCELLED}], {},
                                lambda *_args, **_kwargs: detail_response(task_id, state))

    def test_detail_transport_failure_exits_without_partial_output(self):
        with TemporaryDirectory() as directory:
            capture = Path(directory) / "capture.sse"
            capture.write_text(frame("18", "task.published", {"taskId": ACTIVE})
                               + frame("21", "task.closed", {"taskId": CANCELLED}))
            with patch("sys.argv", ["reconcile.py", str(capture), "--resolve-missing"]), \
                    patch("reconcile.visible_listings", return_value={ACTIVE: {"state": "OPEN"}}), \
                    patch("reconcile.build_opener") as opener, \
                    redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as errors, \
                    self.assertRaises(SystemExit) as failure:
                opener.return_value.open.side_effect = HTTPError(
                    TASK_API + CANCELLED, 503, "Unavailable", Message(), None)
                main()
        self.assertEqual(failure.exception.code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("503", errors.getvalue())

    def test_deadline_is_exclusive_independent_of_event_status_and_due_date(self):
        event = {"type": "task.published", "taskId": "a", "eventStatus": None}
        for cutoff, expected in (
            ("2026-12-09T19:00:00.001Z", "OPEN"),
            ("2026-12-09T19:00:00.000000001Z", "OPEN"),
            ("2026-12-09T19:00:00.000000000Z", "DEADLINE_REACHED"),
            ("2026-12-09T14:00:00-05:00", "DEADLINE_REACHED"),
            ("2026-12-09T18:59:59Z", "DEADLINE_REACHED"),
        ):
            with self.subTest(cutoff=cutoff):
                row, = reconcile([event], {"a": {
                    "state": "OPEN", "applicationClosesAt": cutoff, "dueAt": "2026-12-12T19:00:00Z",
                }}, CHECKED_AT)
                self.assertEqual(row["observedState"], "OPEN")
                self.assertEqual(row["applicationWindow"], expected)
                self.assertEqual(row["applicationClosesAt"], cutoff)

    def test_no_cutoff_is_not_the_same_as_missing_or_unusable_data(self):
        self.assertEqual(application_window({"state": "OPEN", "applicationClosesAt": None},
                                            CHECKED_AT), "OPEN")
        self.assertEqual(application_window({"state": "OPEN"}, CHECKED_AT), "UNKNOWN")
        for value in ("", "not a date", "2026-12-09T20:00:00",
                      "2026-12-09T20:00:00+00:60", "2026-12-32T20:00:00Z", True):
            with self.subTest(value=value):
                self.assertEqual(application_window({"state": "OPEN", "applicationClosesAt": value},
                                                    CHECKED_AT), "UNKNOWN")
        self.assertEqual(application_window({"state": "IN_PROGRESS", "applicationClosesAt": None},
                                            CHECKED_AT), "NOT_OPEN")

    def test_rejects_bad_event_ids(self):
        bad = (frame("0", "task.closed", {}), frame("9", "task.closed", {"id": "8"}),
               frame("12", "task.closed", {}) + frame("11", "task.closed", {}))
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                list(task_events(io.StringIO(data)))

    def test_walks_all_pages_with_unchanged_filters(self):
        pages = iter([
            {"items": [{"taskId": "a", "state": "OPEN", "applicationClosesAt": None}],
             "nextCursor": "opaque_123"},
            {"items": [{"taskId": "b", "state": "IN_PROGRESS"}], "nextCursor": None},
        ])
        calls = []

        def open_url(url, *, timeout):
            calls.append(parse_qs(urlsplit(url).query))
            return io.StringIO(json.dumps(next(pages)))

        self.assertEqual(visible_listings(open_url), {
            "a": {"state": "OPEN", "applicationClosesAt": None}, "b": {"state": "IN_PROGRESS"},
        })
        self.assertEqual(calls, [
            {"includeInProgress": ["true"], "limit": ["100"]},
            {"includeInProgress": ["true"], "limit": ["100"], "cursor": ["opaque_123"]},
        ])

    def test_rejects_repeated_cursor_instead_of_looping(self):
        def open_url(url, *, timeout):
            return io.StringIO('{"items":[],"nextCursor":"repeated"}')

        with self.assertRaisesRegex(ValueError, "repeated"):
            visible_listings(open_url)


if __name__ == "__main__":
    unittest.main()
