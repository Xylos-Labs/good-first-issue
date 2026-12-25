import io
import json
import unittest
from unittest.mock import patch

from gfi import fetch


class TestManualPRLinks(unittest.TestCase):
    def test_batches_manual_links_and_deduplicates_mentions(self):
        repo = "owner/repo"
        prs = [fetch.normalize_pr({"number": number}, repo) for number in (7, 8)]
        nodes = [
            {"number": 45, "repository": {"nameWithOwner": "Owner/Repo"}},
            {"number": 46, "repository": {"nameWithOwner": repo}},
            {"number": 47, "repository": {"nameWithOwner": "different/repo"}},
            {"number": 99, "repository": {"nameWithOwner": repo}},
        ]
        result = {
            "data": {
                "repository": {
                    "pr7": {"closingIssuesReferences": {"nodes": nodes}},
                    "pr8": {"closingIssuesReferences": {"nodes": []}},
                }
            }
        }
        with patch.object(
            fetch.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(result).encode())
        ) as open_url:
            manual_links = fetch.fetch_manual_pr_links(repo, prs, "test")

        open_url.assert_called_once()
        payload = json.loads(open_url.call_args.args[0].data)
        self.assertEqual(payload["variables"], {"owner": "owner", "name": "repo"})
        self.assertIn("userLinkedOnly: true", payload["query"])
        self.assertIn("pullRequest(number: 8)", payload["query"])
        issues = [
            fetch.normalize_issue({"number": number}, repo, "Python", 1, ["help wanted"])
            for number in (45, 46, 47, 48)
        ]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #46", 8: "See #48"}, manual_links)

        self.assertEqual([pr["linked_issue_numbers"] for pr in linked], [[45, 46], [48]])
        self.assertEqual([issue["linked_prs"] for issue in issues], [[7], [7], [], [8]])

    def test_graphql_errors_are_reported(self):
        prs = [fetch.normalize_pr({"number": 7}, "owner/repo")]
        response = io.BytesIO(b'{"errors": [{"message": "API unavailable"}]}')
        with (
            patch.object(fetch.urllib.request, "urlopen", return_value=response),
            self.assertRaisesRegex(ValueError, "did not return manual PR links"),
        ):
            fetch.fetch_manual_pr_links("owner/repo", prs, "test")
