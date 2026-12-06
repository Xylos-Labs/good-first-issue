"""Tests for gfi.fetch helpers. Stdlib unittest, no network access."""
import contextlib
import io
import os
import tempfile
from unittest import mock
from unittest.mock import patch
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gfi import fetch  # noqa: E402


def sample_issue(**overrides):
    raw = {
        "number": 42,
        "title": "Add a --json flag",
        "html_url": "https://github.com/Xylos-Labs/agent-memory-mini/issues/42",
        "labels": [{"name": "good first issue"}, {"name": "help wanted"}],
        "created_at": "2026-12-01T10:00:00Z",
        "user": {"login": "someone"},
    }
    raw.update(overrides)
    return raw


def sample_pr(**overrides):
    raw = {
        "number": 7,
        "title": "Add --json flag",
        "html_url": "https://github.com/Xylos-Labs/agent-memory-mini/pull/7",
        "state": "open",
        "user": {"login": "someone"},
        "body": "Fixes #42",
    }
    raw.update(overrides)
    return raw


class TestParseRepoList(unittest.TestCase):
    def test_basic(self):
        text = "owner/a\nowner/b\n"
        self.assertEqual(fetch.parse_repo_list(text), ["owner/a", "owner/b"])

    def test_ignores_blank_comment_and_bad_lines(self):
        text = "\n# a comment\nowner/a\nnot-a-repo\n  owner/b  \n"
        self.assertEqual(fetch.parse_repo_list(text), ["owner/a", "owner/b"])

    def test_deduplicates(self):
        text = "owner/a\nowner/a\nowner/b\n"
        self.assertEqual(fetch.parse_repo_list(text), ["owner/a", "owner/b"])


class TestBuildHeaders(unittest.TestCase):
    def test_without_token(self):
        headers = fetch.build_headers(None)
        self.assertNotIn("Authorization", headers)
        self.assertIn("Accept", headers)

    def test_with_token(self):
        headers = fetch.build_headers("abc123")
        self.assertEqual(headers["Authorization"], "Bearer abc123")


class TestNormalizeIssue(unittest.TestCase):
    def test_normal_case(self):
        issue = fetch.normalize_issue(sample_issue(), "owner/a", "Python", 123, ["good first issue"])
        self.assertEqual(
            issue,
            {
                "repo": "owner/a",
                "number": 42,
                "title": "Add a --json flag",
                "url": "https://github.com/Xylos-Labs/agent-memory-mini/issues/42",
                "labels": ["good first issue", "help wanted"],
                "matched_labels": ["good first issue"],
                "created_at": "2026-12-01T10:00:00Z",
                "author": "someone",
                "language": "Python",
                "stars": 123,
                "linked_prs": [],
            },
        )

    def test_pull_request_is_filtered_out(self):
        raw = sample_issue(pull_request={"url": "https://api.github.com/repos/x/y/pulls/1"})
        self.assertIsNone(fetch.normalize_issue(raw, "owner/a", "Python", 1, ["help wanted"]))

    def test_missing_optional_fields(self):
        raw = {"number": 7, "title": "No labels here"}
        issue = fetch.normalize_issue(raw, "owner/a", None, 0, ["help wanted"])
        self.assertEqual(issue["labels"], [])
        self.assertEqual(issue["author"], "")
        self.assertEqual(issue["language"], None)
        self.assertEqual(issue["url"], "")
        self.assertEqual(issue["matched_labels"], ["help wanted"])


class TestSortIssues(unittest.TestCase):
    def test_newest_first(self):
        issues = [
            {"created_at": "2026-01-01T00:00:00Z"},
            {"created_at": "2026-12-01T00:00:00Z"},
            {"created_at": "2026-06-01T00:00:00Z"},
        ]
        result = fetch.sort_issues_newest_first(issues)
        self.assertEqual(
            [i["created_at"] for i in result],
            ["2026-12-01T00:00:00Z", "2026-06-01T00:00:00Z", "2026-01-01T00:00:00Z"],
        )


class TestIssueRefs(unittest.TestCase):
    def test_extract_refs(self):
        self.assertEqual(fetch.extract_issue_refs("Fixes #123 and closes #45"), [123, 45])
        self.assertEqual(fetch.extract_issue_refs("No refs here"), [])
        self.assertEqual(fetch.extract_issue_refs(""), [])
        self.assertEqual(fetch.extract_issue_refs("Issue #7, also #7 again"), [7, 7])

    def test_normalize_pr(self):
        pr = fetch.normalize_pr(sample_pr(), "owner/a")
        self.assertEqual(
            pr,
            {
                "repo": "owner/a",
                "pr_number": 7,
                "pr_title": "Add --json flag",
                "pr_url": "https://github.com/Xylos-Labs/agent-memory-mini/pull/7",
                "author": "someone",
                "state": "open",
                "linked_issue_numbers": [],
            },
        )

    def test_link_pr_to_issue_via_body(self):
        issues = [fetch.normalize_issue(sample_issue(), "owner/a", "Python", 1, ["good first issue"])]
        prs = [fetch.normalize_pr(sample_pr(), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #42"})
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["linked_issue_numbers"], [42])
        self.assertEqual(issues[0]["linked_prs"], [7])

    def test_link_pr_to_issue_via_title(self):
        issues = [fetch.normalize_issue(sample_issue(), "owner/a", "Python", 1, ["good first issue"])]
        prs = [fetch.normalize_pr(sample_pr(title="Fix #42 for real", body=""), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: ""})
        self.assertEqual(linked[0]["linked_issue_numbers"], [42])
        self.assertEqual(issues[0]["linked_prs"], [7])

    def test_pr_without_tracked_ref_is_not_linked(self):
        issues = [fetch.normalize_issue(sample_issue(), "owner/a", "Python", 1, ["good first issue"])]
        prs = [fetch.normalize_pr(sample_pr(body="Fixes #999"), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #999"})
        self.assertEqual(linked, [])
        self.assertEqual(issues[0]["linked_prs"], [])

    def test_pr_linking_multiple_issues(self):
        issue_a = fetch.normalize_issue(sample_issue(), "owner/a", "Python", 1, ["good first issue"])
        issue_b = fetch.normalize_issue(sample_issue(number=43), "owner/a", "Python", 1, ["help wanted"])
        prs = [fetch.normalize_pr(sample_pr(body="Closes #42 and #43"), "owner/a")]
        linked = fetch.link_prs_to_issues([issue_a, issue_b], prs, {7: "Closes #42 and #43"})
        self.assertEqual(linked[0]["linked_issue_numbers"], [42, 43])
        self.assertEqual(issue_a["linked_prs"], [7])
        self.assertEqual(issue_b["linked_prs"], [7])


class TestRepoTable(unittest.TestCase):
    def test_tracked_issues_url(self):
        url = fetch.tracked_issues_url("owner/a")
        self.assertTrue(url.startswith("https://github.com/owner/a/issues?q="))
        self.assertIn("good", url)
        self.assertIn("help", url)

    def test_build_rows_keeps_repo_order(self):
        repos = ["owner/b", "owner/a"]
        meta = {"owner/a": {"language": "Python", "stars": 5}}
        counts = {"owner/a": 3}
        pr_counts = {"owner/a": 1}
        rows = fetch.build_repo_rows(repos, meta, counts, pr_counts)
        self.assertEqual([r["repo"] for r in rows], ["owner/b", "owner/a"])
        self.assertEqual(rows[0]["language"], "-")
        self.assertEqual(rows[0]["count"], 0)
        self.assertEqual(rows[0]["pr_count"], 0)
        self.assertEqual(rows[1]["language"], "Python")
        self.assertEqual(rows[1]["count"], 3)
        self.assertEqual(rows[1]["pr_count"], 1)

    def test_render_table(self):
        rows = [
            {
                "repo": "owner/a",
                "language": "Python",
                "count": 2,
                "stars": 10,
                "pr_count": 1,
                "url": "https://github.com/owner/a/issues?q=x",
            }
        ]
        table = fetch.render_repo_table(rows)
        self.assertIn("| Repository | Language | Stars | Open issues | Open linked PRs |", table)
        self.assertIn("[owner/a](https://github.com/owner/a)", table)
        self.assertIn("| Python | 10 | [2](https://github.com/owner/a/issues?q=x) | 1 |", table)

    def test_update_readme_table(self):
        readme = "# Title\n\n<!-- BEGIN REPOS -->\n\nold table\n\n<!-- END REPOS -->\n\nMore text.\n"
        updated = fetch.update_readme_table(readme, "| new | table |")
        self.assertIn("| new | table |", updated)
        self.assertNotIn("old table", updated)
        self.assertIn("More text.", updated)
        self.assertIn("<!-- BEGIN REPOS -->", updated)
        self.assertIn("<!-- END REPOS -->", updated)

    def test_update_readme_table_missing_markers(self):
        readme = "# Title\n\nNo markers here.\n"
        self.assertEqual(fetch.update_readme_table(readme, "| new |"), readme)


class TestByLanguage(unittest.TestCase):
    def test_groups_repos_and_sums_issues(self):
        rows = [
            {"repo": "owner/py-a", "language": "Python", "count": 3, "stars": 1, "pr_count": 0, "url": "u"},
            {"repo": "owner/py-b", "language": "Python", "count": 2, "stars": 1, "pr_count": 0, "url": "u"},
            {"repo": "owner/go-a", "language": "Go", "count": 4, "stars": 1, "pr_count": 0, "url": "u"},
        ]
        self.assertEqual(
            fetch.build_by_language(rows),
            {
                "Python": {"repos": 2, "issues": 5},
                "Go": {"repos": 1, "issues": 4},
            },
        )

    def test_ordered_by_issues_desc_then_name_asc(self):
        rows = [
            {"repo": "owner/a", "language": "Rust", "count": 3, "stars": 0, "pr_count": 0, "url": "u"},
            {"repo": "owner/b", "language": "Go", "count": 3, "stars": 0, "pr_count": 0, "url": "u"},
            {"repo": "owner/c", "language": "Python", "count": 10, "stars": 0, "pr_count": 0, "url": "u"},
        ]
        self.assertEqual(
            list(fetch.build_by_language(rows)),
            ["Python", "Go", "Rust"],
        )

    def test_unknown_language_for_missing_language(self):
        rows = [
            {"repo": "owner/a", "language": "-", "count": 1, "stars": 0, "pr_count": 0, "url": "u"},
            {"repo": "owner/b", "language": "-", "count": 0, "stars": 0, "pr_count": 0, "url": "u"},
        ]
        self.assertEqual(
            fetch.build_by_language(rows),
            {"Unknown": {"repos": 2, "issues": 1}},
        )

    def test_zero_issue_repos_still_count(self):
        rows = [
            {"repo": "owner/a", "language": "Python", "count": 0, "stars": 0, "pr_count": 0, "url": "u"},
        ]
        self.assertEqual(
            fetch.build_by_language(rows),
            {"Python": {"repos": 1, "issues": 0}},
        )

    def test_empty_rows(self):
        self.assertEqual(fetch.build_by_language([]), {})


class TestMainByLanguage(unittest.TestCase):
    def test_fetch_output_by_language_matches_readme_table(self):
        import json

        def mock_issue(number):
            return {"number": number, "created_at": "2026-12-01T10:00:00Z", "linked_prs": []}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repos_file = root / "repositories.txt"
            repos_file.write_text("owner/py-a\nowner/py-b\nowner/go-a\nowner/nolang\n")
            issues_file = root / "issues.json"
            prs_file = root / "pull_requests.json"
            readme_file = root / "README.md"
            readme_file.write_text(
                "# Title\n\n<!-- BEGIN REPOS -->\n\nold\n\n<!-- END REPOS -->\n"
            )
            with (
                patch.object(fetch, "REPOS_FILE", repos_file),
                patch.object(fetch, "ISSUES_FILE", issues_file),
                patch.object(fetch, "PRS_FILE", prs_file),
                patch.object(fetch, "README_FILE", readme_file),
                patch.dict(os.environ, {"GITHUB_TOKEN": "test"}),
                patch.object(
                    fetch,
                    "fetch_repo_issues",
                    side_effect=[
                        ([mock_issue(1), mock_issue(2)], "Python", 10, ""),
                        ([mock_issue(3)], "Python", 5, ""),
                        ([mock_issue(4), mock_issue(5), mock_issue(6)], "Go", 7, ""),
                        ([], None, 0, ""),
                    ],
                ),
                patch.object(fetch, "fetch_repo_prs", return_value=([], {}, "")),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(fetch.main([]), 0)
            payload = json.loads(issues_file.read_text(encoding="utf-8"))
            self.assertEqual(
                payload["by_language"],
                {
                    "Go": {"repos": 1, "issues": 3},
                    "Python": {"repos": 2, "issues": 3},
                    "Unknown": {"repos": 1, "issues": 0},
                },
            )
            # Counts match the totals in the same payload.
            self.assertEqual(
                sum(entry["issues"] for entry in payload["by_language"].values()),
                payload["issue_count"],
            )
            self.assertEqual(
                sum(entry["repos"] for entry in payload["by_language"].values()),
                payload["repos_tracked"],
            )
            # And the README table written in the same run agrees.
            table = readme_file.read_text(encoding="utf-8")
            self.assertIn("| Python | 10 | [2](", table)
            self.assertIn("| Python | 5 | [1](", table)
            self.assertIn("| Go | 7 | [3](", table)
            self.assertIn("| - | 0 | [0](", table)
class TestRepoHealthCheck(unittest.TestCase):
    def test_archived_and_renamed_repo(self):
        fake_meta = {
            "archived": True,
            "full_name": "owner/new-name",
            "language": "Python",
            "stargazers_count": 10,
        }
        notes: list[str] = []
        with mock.patch.object(fetch, "api_get", side_effect=[fake_meta, [], []]):
            issues, lang, stars, err = fetch.fetch_repo_issues(
                "owner/old-name", None, notes_out=notes
            )
        self.assertEqual(issues, [])
        self.assertEqual(lang, "Python")
        self.assertEqual(stars, 10)
        self.assertEqual(err, "")
        self.assertEqual(notes, ["archived", "renamed to owner/new-name"])

    def test_archived_only_repo(self):
        fake_meta = {
            "archived": True,
            "full_name": "owner/repo",
            "language": "Python",
            "stargazers_count": 5,
        }
        notes: list[str] = []
        with mock.patch.object(fetch, "api_get", side_effect=[fake_meta, [], []]):
            fetch.fetch_repo_issues("owner/repo", None, notes_out=notes)
        self.assertEqual(notes, ["archived"])

    def test_renamed_only_repo(self):
        fake_meta = {
            "archived": False,
            "full_name": "owner/new-repo",
            "language": "Python",
            "stargazers_count": 5,
        }
        notes: list[str] = []
        with mock.patch.object(fetch, "api_get", side_effect=[fake_meta, [], []]):
            fetch.fetch_repo_issues("owner/old-repo", None, notes_out=notes)
        self.assertEqual(notes, ["renamed to owner/new-repo"])

    def test_fine_repo(self):
        fake_meta = {
            "archived": False,
            "full_name": "owner/repo",
            "language": "Python",
            "stargazers_count": 5,
        }
        notes: list[str] = []
        with mock.patch.object(fetch, "api_get", side_effect=[fake_meta, [], []]):
            fetch.fetch_repo_issues("owner/repo", None, notes_out=notes)
        self.assertEqual(notes, [])
if __name__ == "__main__":
    unittest.main()
