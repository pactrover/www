from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from reconcile import main, reconcile, task_events, visible_states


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
                    patch("reconcile.visible_states", return_value={"a": "OPEN"}) as lookup, \
                    redirect_stdout(output):
                main()
        lookup.assert_called_once_with()
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], [
            {"id": "10", "type": "task.published", "taskId": "a",
             "eventStatus": None, "observedState": "OPEN"}
        ])

    def test_invalid_utf8_in_complete_frame_is_not_ignored(self):
        invalid = frame("10", "task.published", {"taskId": "a"}).encode("utf-8")
        invalid = invalid.replace(b'"a"', b'"\xff"')
        with TemporaryDirectory() as directory:
            capture = Path(directory) / "capture.sse"
            capture.write_bytes(invalid)
            with patch("sys.argv", ["reconcile.py", str(capture)]), \
                    patch("reconcile.visible_states") as lookup, self.assertRaises(UnicodeDecodeError):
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
        rows = list(reconcile(events, {"a": "IN_PROGRESS"}))
        self.assertEqual([x["observedState"] for x in rows],
                         ["IN_PROGRESS", "IN_PROGRESS", "NO_PUBLIC_TASK_ID", "NOT_IN_ACTIVE_LIST"])
        self.assertEqual([x["eventStatus"] for x in rows], [None, "IN_PROGRESS", None, "IN_PROGRESS"])

    def test_rejects_bad_event_ids(self):
        bad = (frame("0", "task.closed", {}), frame("9", "task.closed", {"id": "8"}),
               frame("12", "task.closed", {}) + frame("11", "task.closed", {}))
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                list(task_events(io.StringIO(data)))

    def test_walks_all_pages_with_unchanged_filters(self):
        pages = iter([
            {"items": [{"taskId": "a", "state": "OPEN"}], "nextCursor": "opaque_123"},
            {"items": [{"taskId": "b", "state": "IN_PROGRESS"}], "nextCursor": None},
        ])
        calls = []

        def open_url(url, *, timeout):
            calls.append(parse_qs(urlsplit(url).query))
            return io.StringIO(json.dumps(next(pages)))

        self.assertEqual(visible_states(open_url), {"a": "OPEN", "b": "IN_PROGRESS"})
        self.assertEqual(calls, [
            {"includeInProgress": ["true"], "limit": ["100"]},
            {"includeInProgress": ["true"], "limit": ["100"], "cursor": ["opaque_123"]},
        ])

    def test_rejects_repeated_cursor_instead_of_looping(self):
        def open_url(url, *, timeout):
            return io.StringIO('{"items":[],"nextCursor":"repeated"}')

        with self.assertRaisesRegex(ValueError, "repeated"):
            visible_states(open_url)


if __name__ == "__main__":
    unittest.main()
