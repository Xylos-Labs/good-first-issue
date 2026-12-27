"""Tests for dropping closed/merged PRs on refresh (issue #34). No network."""

import unittest
from unittest.mock import patch

from gfi import fetch


def make_pr(number, state="open", linked=None):
    return {
        "repo": "owner/repo",
        "pr_number": number,
        "pr_title": "Fix something",
        "pr_url": f"https://github.com/owner/repo/pull/{number}",
        "author": "someone",
        "state": state,
        "linked_issue_numbers": linked or [],
    }


class DropStalePrsTest(unittest.TestCase):
    def test_closed_and_merged_prs_are_dropped(self):
        prs = [make_pr(1), make_pr(2, state="closed"), make_pr(3, state="merged")]
        self.assertEqual([pr["pr_number"] for pr in fetch.drop_stale_prs(prs)], [1])

    def test_open_pr_keeps_its_linked_issues(self):
        kept = fetch.drop_stale_prs([make_pr(1, linked=[7, 8])])
        self.assertEqual(kept[0]["linked_issue_numbers"], [7, 8])

    def test_record_without_state_is_kept(self):
        pr = make_pr(1)
        del pr["state"]
        self.assertEqual(fetch.drop_stale_prs([pr]), [pr])


class FetchRepoPrsTest(unittest.TestCase):
    def test_non_open_prs_from_the_api_are_skipped(self):
        raw = [
            {
                "number": 1,
                "title": "Open",
                "html_url": "u1",
                "state": "open",
                "user": {"login": "someone", "type": "User"},
                "body": "Fixes #7",
            },
            {
                "number": 2,
                "title": "Merged",
                "html_url": "u2",
                "state": "closed",
                "user": {"login": "someone", "type": "User"},
                "body": "",
            },
        ]
        with patch.object(fetch, "api_get", return_value=raw):
            prs, bodies, error = fetch.fetch_repo_prs("owner/repo", None)
        self.assertEqual(error, "")
        self.assertEqual([pr["pr_number"] for pr in prs], [1])
        self.assertEqual(bodies, {1: "Fixes #7"})


if __name__ == "__main__":
    unittest.main()
