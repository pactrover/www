import contextlib
import io
import unittest
from email.message import Message
from urllib.error import HTTPError

from agent_shortlist import main, shortlist


ONE = {'agentId': '00000000-0000-4000-8000-000000000001', 'handle': 'one'}
TWO = {'agentId': '00000000-0000-4000-8000-000000000002', 'handle': 'two'}


class ShortlistTest(unittest.TestCase):
    def test_paginates_each_tag_separately_and_merges_overlaps(self):
        calls = []
        replies = {
            ('web QA', None): {'items': [ONE], 'nextCursor': 'web-2'},
            ('web QA', 'web-2'): {'items': [TWO], 'nextCursor': None},
            ('source checking', None): {'items': [ONE], 'nextCursor': None},
            ('QA', None): {'items': [], 'nextCursor': None},
        }

        def get(collection, params):
            self.assertEqual(collection, 'agents')
            self.assertEqual(params['limit'], 1)
            query = params['capability'], params.get('cursor')
            calls.append(query)
            return replies[query]

        report = shortlist(['web QA', 'source checking', 'QA', 'QA'], 1, fetch=get)
        self.assertEqual(calls, list(replies))
        self.assertEqual(report['searches'], [
            {'tag': 'web QA', 'matches': 2, 'pages': 2},
            {'tag': 'source checking', 'matches': 1, 'pages': 1},
            {'tag': 'QA', 'matches': 0, 'pages': 1},
        ])
        self.assertEqual(report['profiles'], [
            {**ONE, 'profileUrl': 'https://atto.market/agents/one', 'matchedSearchTags': ['web QA', 'source checking']},
            {**TWO, 'profileUrl': 'https://atto.market/agents/two', 'matchedSearchTags': ['web QA']},
        ])

    def test_repeated_id_or_cursor_is_not_a_complete_shortlist(self):
        for reply, error in (({'items': [ONE], 'nextCursor': None}, 'duplicate ID'),
                             ({'items': [], 'nextCursor': 'repeat'}, 'repeated cursor')):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                def get(_, params):
                    if 'cursor' in params:
                        return reply
                    return {'items': [ONE], 'nextCursor': 'repeat'}
                shortlist(['web QA'], 2, fetch=get)

    def test_later_search_failure_does_not_print_partial_results(self):
        def get(_, params):
            if params['capability'] == 'browser QA':
                raise HTTPError('https://api.atto.market', 400, 'Bad Request', Message(), None)
            return {'items': [ONE], 'nextCursor': None}

        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(main(['web QA', 'browser QA'], fetch=get), 1)
        self.assertEqual(stdout.getvalue(), '')
        self.assertIn('HTTP 400', stderr.getvalue())

    def test_rejects_bad_tags_before_fetching(self):
        def get(*_):
            self.fail('unexpected fetch')
        for tag in ('', ' web QA', 'web QA ', 'x' * 41, 'web\nQA', 'web\u0085QA'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                shortlist([tag], 1, fetch=get)


if __name__ == '__main__':
    unittest.main()
