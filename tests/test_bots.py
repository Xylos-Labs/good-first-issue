import unittest
from unittest.mock import patch

from gfi import fetch


class BotTests(unittest.TestCase):
    def test_filter_by_type_and_login_before_linking(self):
        raw = [
            {"number": 1, "user": {"login": "dependabot[bot]"}, "body": "Fixes #42"},
            {
                "number": 2,
                "user": {"login": "service", "type": "Bot"},
                "body": "Fixes #42",
            },
            {
                "number": 3,
                "user": {"login": "human", "type": "User"},
                "body": "Fixes #42",
            },
        ]
        with patch.object(fetch, "api_get", return_value=raw):
            prs, bodies, error = fetch.fetch_repo_prs("owner/repo", None)
        self.assertEqual(error, "")
        self.assertEqual([p["pr_number"] for p in prs], [3])
        self.assertEqual(bodies, {3: "Fixes #42"})
        issues = [{"number": 42, "linked_prs": []}]
        self.assertEqual(len(fetch.link_prs_to_issues(issues, prs, bodies)), 1)
        self.assertEqual(issues[0]["linked_prs"], [3])
