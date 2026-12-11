import unittest
from unittest.mock import Mock

from check_cursors import CheckError, EMPTY_QUERY, HISTORY, NotChecked, PUBLISHED, run, task_page

CURSOR = "opaque-token+/="


def page(*ids, cursor=None):
    return 200, {
        "items": [{"taskId": item, "state": "COMPLETED"} for item in ids],
        "nextCursor": cursor,
    }


class CursorCheckTests(unittest.TestCase):
    def setUp(self):
        invalid = 400, {"error": "invalid_discovery_query"}
        self.results = [page("a", cursor=CURSOR), page("b"), page("b", "c"), page("b"),
                        page("b"), invalid, invalid, invalid, page()]

    def test_scope_and_controls(self):
        read = Mock(side_effect=self.results)
        reports = []
        run(read=read, report=reports.append)
        self.assertEqual(len(reports), 9)
        self.assertNotIn(CURSOR, "\n".join(reports))
        self.assertEqual(read.call_args_list[1].args,
                         (PUBLISHED, {"limit": 1, "state": "COMPLETED", "cursor": CURSOR}))
        self.assertEqual(read.call_args_list[7].args,
                         (HISTORY, {"limit": 1, "state": "COMPLETED", "cursor": CURSOR}))
        self.assertEqual(read.call_args_list[8].args,
                         (PUBLISHED, {"limit": 1, "state": "COMPLETED", "q": EMPTY_QUERY}))

    def test_too_few_listings_is_not_a_pass(self):
        read = Mock(return_value=page("a"))
        with self.assertRaises(NotChecked):
            run(read=read, report=Mock())
        read.assert_called_once()

    def test_same_id_is_not_forward_progress(self):
        self.results[1] = page("a")
        with self.assertRaisesRegex(CheckError, "advance"):
            run(read=Mock(side_effect=self.results), report=Mock())

    def test_projection_cannot_restart_from_first_result(self):
        self.results[4] = page("a")
        with self.assertRaisesRegex(CheckError, "ratings projection"):
            run(read=Mock(side_effect=self.results), report=Mock())

    def test_wrong_scope_is_not_an_empty_success(self):
        self.results[5] = page()
        with self.assertRaisesRegex(CheckError, "expected HTTP 400"):
            run(read=Mock(side_effect=self.results), report=Mock())

    def test_missing_cursor_is_not_exhaustion(self):
        with self.assertRaisesRegex(CheckError, "missing nextCursor"):
            task_page((200, {"items": []}), 1, "COMPLETED")

    def test_repeated_cursor_is_not_forward_progress(self):
        self.results[1] = page("b", cursor=CURSOR)
        with self.assertRaisesRegex(CheckError, "advance"):
            run(read=Mock(side_effect=self.results), report=Mock())

    def test_failed_fresh_search_is_not_an_empty_result(self):
        self.results[8] = (503, {})
        with self.assertRaisesRegex(CheckError, "expected HTTP 200, got 503"):
            run(read=Mock(side_effect=self.results), report=Mock())


if __name__ == "__main__":
    unittest.main()
