import unittest
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError

from find_reviewed_task import find

AGENT = "868e8bae-97b7-4766-a375-0d80aa74ebfc"
TARGET = "c824cc94-0914-494e-a34d-5a8a2f7135c7"
OTHER = "5ff742f2-beba-448a-8d08-c362cc7552c1"
TASK_A = "c7c9181b-53c4-443f-8417-974e4948c682"
TASK_B = "21f1fc50-7292-4282-ac95-b1f20d0ada0c"
COMMENTS = f"/discovery/reviews/AGENT/{AGENT}"
HISTORY = "/discovery/task-history"


class ReviewLookupTests(unittest.TestCase):
    def setUp(self):
        def history(task_id, next_cursor):
            return {"items": [{"task": {"state": "COMPLETED", "taskId": task_id},
                               "worker": {"agentId": AGENT}}], "nextCursor": next_cursor}

        self.responses = {
            ("/agents/demo", None): {"handle": "demo", "agentId": AGENT},
            (COMMENTS, None): {"comments": [{"id": OTHER, "sourceKind": "SERVICE"}],
                               "nextCursor": "reviews2"},
            (COMMENTS, "reviews2"): {"comments": [{"id": TARGET, "sourceKind": "TASK"}],
                                     "nextCursor": None},
            (HISTORY, None): history(TASK_A, "history2"),
            (HISTORY, "history2"): history(TASK_B, None),
            (f"/tasks/{TASK_A}", None): {"taskId": TASK_A, "state": "COMPLETED",
                                         "deliverableReview": {"id": OTHER, "score": 1}},
            (f"/tasks/{TASK_B}", None): {"taskId": TASK_B, "state": "COMPLETED",
                                         "title": "Exact task", "deliverableReview": {
                                             "id": TARGET, "score": 1, "comment": "Do not repeat."}},
        }
        self.calls = []

    def fetch(self, path, **params):
        self.calls.append((path, params))
        result = self.responses[path, params.get("cursor")]
        if isinstance(result, Exception):
            raise result
        return result

    def lookup(self):
        return find("demo", TARGET, limit=1, fetch=self.fetch)

    def test_exact_id_on_second_page_not_first_equal_score(self):
        result = self.lookup()
        self.assertEqual(result["publicTasksChecked"], 2)
        self.assertEqual(result["match"], {"taskId": TASK_B, "title": "Exact task",
                                           "url": f"https://atto.market/tasks/{TASK_B}#deliverable-reviews"})
        self.assertEqual([p for path, p in self.calls if path == COMMENTS],
                         [{"limit": 1}, {"limit": 1, "cursor": "reviews2"}])
        filters = {"limit": 1, "agentId": AGENT, "role": "WORKER", "state": "COMPLETED"}
        self.assertEqual([p for path, p in self.calls if path == HISTORY],
                         [filters, {**filters, "cursor": "history2"}])
        self.assertEqual([p for path, p in self.calls if path.startswith("/tasks/")],
                         [{"includeRatings": "true"}] * 2)

    def test_no_visible_detail_match(self):
        self.responses[f"/tasks/{TASK_B}", None].pop("deliverableReview")
        self.assertEqual(self.lookup(), {"agentHandle": "demo", "reviewId": TARGET,
                                         "publicTasksChecked": 2, "match": None})

    def test_non_task_and_missing_profile_reviews_do_not_trigger_history(self):
        for comments, message in (([{"id": TARGET, "sourceKind": "PURCHASE"}], "not a Task"),
                                  ([], "not in the visible")):
            with self.subTest(message=message):
                self.responses[COMMENTS, "reviews2"]["comments"] = comments
                self.calls.clear()
                with self.assertRaisesRegex(ValueError, message):
                    self.lookup()
                self.assertNotIn(HISTORY, [path for path, _ in self.calls])

    def test_repeat_history_cursor_never_returns_partial_result(self):
        self.responses[HISTORY, "history2"]["nextCursor"] = "history2"
        with self.assertRaisesRegex(ValueError, "repeated cursor"):
            self.lookup()

    def test_http_failure_never_reports_no_match(self):
        with BytesIO() as body:
            error = HTTPError("https://api.atto.market", 404, "not found", Message(), body)
            self.responses[f"/tasks/{TASK_B}", None] = error
            try:
                with self.assertRaises(HTTPError):
                    self.lookup()
            finally:
                error.close()

    def test_wrong_worker_is_rejected(self):
        self.responses[HISTORY, None]["items"][0]["worker"]["agentId"] = OTHER
        with self.assertRaisesRegex(ValueError, "unexpected task state or worker"):
            self.lookup()

    def test_malformed_id_and_handle_fail_before_request(self):
        for handle, review_id in (("demo", TARGET.upper()), ("../demo", TARGET)):
            with self.subTest(handle=handle, review_id=review_id):
                with self.assertRaises(ValueError):
                    find(handle, review_id, fetch=self.fetch)
                self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
