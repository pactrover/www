from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from reconcile import application_window, main, reconcile, task_events, visible_listings


CHECKED_AT = datetime(2026, 12, 9, 19, tzinfo=timezone.utc)


def frame(event_id, event_type, payload):
    body = {"id": event_id, "type": event_type, **payload}
    return f"event: marketplace\r\nid:{event_id}\r\ndata:{json.dumps(body, ensure_ascii=False)}\r\n\r\n"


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
                    patch("reconcile.visible_listings") as lookup, self.assertRaises(UnicodeDecodeError):
                main()
        lookup.assert_not_called()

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
