"""Tests for gfi.fetch helpers. Stdlib unittest, no network access."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gfi import fetch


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

    def test_ignores_blank_and_comment_lines(self):
        text = "\n# a comment\nowner/a\n  owner/b  \n"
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
        issue = fetch.normalize_issue(
            sample_issue(), "owner/a", "Python", 123, ["good first issue"]
        )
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
        issues = [
            fetch.normalize_issue(sample_issue(), "owner/a", "Python", 1, ["good first issue"])
        ]
        prs = [fetch.normalize_pr(sample_pr(), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #42"})
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["linked_issue_numbers"], [42])
        self.assertEqual(issues[0]["linked_prs"], [7])

    def test_link_pr_to_issue_via_title(self):
        issues = [
            fetch.normalize_issue(sample_issue(), "owner/a", "Python", 1, ["good first issue"])
        ]
        prs = [fetch.normalize_pr(sample_pr(title="Fix #42 for real", body=""), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: ""})
        self.assertEqual(linked[0]["linked_issue_numbers"], [42])
        self.assertEqual(issues[0]["linked_prs"], [7])

    def test_pr_without_tracked_ref_is_not_linked(self):
        issues = [
            fetch.normalize_issue(sample_issue(), "owner/a", "Python", 1, ["good first issue"])
        ]
        prs = [fetch.normalize_pr(sample_pr(body="Fixes #999"), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #999"})
        self.assertEqual(linked, [])
        self.assertEqual(issues[0]["linked_prs"], [])

    def test_pr_linking_multiple_issues(self):
        issue_a = fetch.normalize_issue(
            sample_issue(), "owner/a", "Python", 1, ["good first issue"]
        )
        issue_b = fetch.normalize_issue(
            sample_issue(number=43), "owner/a", "Python", 1, ["help wanted"]
        )
        prs = [fetch.normalize_pr(sample_pr(body="Closes #42 and #43"), "owner/a")]
        linked = fetch.link_prs_to_issues([issue_a, issue_b], prs, {7: "Closes #42 and #43"})
        self.assertEqual(linked[0]["linked_issue_numbers"], [42, 43])
        self.assertEqual(issue_a["linked_prs"], [7])
        self.assertEqual(issue_b["linked_prs"], [7])


class TestLinkPrsToIssues(unittest.TestCase):
    """Direct tests for the PR-linking rules in issue #16."""

    def test_fixes_123_in_body_links_issue_123(self):
        issues = [
            fetch.normalize_issue(
                sample_issue(number=123), "owner/a", "Python", 1, ["good first issue"]
            )
        ]
        prs = [fetch.normalize_pr(sample_pr(body="Fixes #123"), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #123"})
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["linked_issue_numbers"], [123])
        self.assertEqual(issues[0]["linked_prs"], [7])

    def test_untracked_ref_ignored_alongside_tracked_ref(self):
        issues = [
            fetch.normalize_issue(
                sample_issue(number=123), "owner/a", "Python", 1, ["good first issue"]
            )
        ]
        prs = [fetch.normalize_pr(sample_pr(body="Fixes #123 and #999"), "owner/a")]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #123 and #999"})
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["linked_issue_numbers"], [123])
        self.assertEqual(issues[0]["linked_prs"], [7])

    def test_pr_linking_two_tracked_issues_lists_both(self):
        issue_a = fetch.normalize_issue(
            sample_issue(number=123), "owner/a", "Python", 1, ["good first issue"]
        )
        issue_b = fetch.normalize_issue(
            sample_issue(number=124), "owner/a", "Python", 1, ["help wanted"]
        )
        prs = [fetch.normalize_pr(sample_pr(body="Fixes #123, closes #124"), "owner/a")]
        linked = fetch.link_prs_to_issues([issue_a, issue_b], prs, {7: "Fixes #123, closes #124"})
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["linked_issue_numbers"], [123, 124])
        self.assertEqual(issue_a["linked_prs"], [7])
        self.assertEqual(issue_b["linked_prs"], [7])

    def test_same_issue_mentioned_twice_links_once(self):
        issues = [
            fetch.normalize_issue(
                sample_issue(number=123), "owner/a", "Python", 1, ["good first issue"]
            )
        ]
        prs = [
            fetch.normalize_pr(
                sample_pr(title="Fix #123", body="Fixes #123, see also #123"), "owner/a"
            )
        ]
        linked = fetch.link_prs_to_issues(issues, prs, {7: "Fixes #123, see also #123"})
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["linked_issue_numbers"], [123])
        self.assertEqual(issues[0]["linked_prs"], [7])

    def test_linked_prs_filled_for_every_pr_linking_the_issue(self):
        issue_linked = fetch.normalize_issue(
            sample_issue(number=123), "owner/a", "Python", 1, ["good first issue"]
        )
        issue_unlinked = fetch.normalize_issue(
            sample_issue(number=124), "owner/a", "Python", 1, ["help wanted"]
        )
        prs = [
            fetch.normalize_pr(sample_pr(number=7, body="Fixes #123"), "owner/a"),
            fetch.normalize_pr(sample_pr(number=8, body="Closes #123"), "owner/a"),
        ]
        linked = fetch.link_prs_to_issues(
            [issue_linked, issue_unlinked], prs, {7: "Fixes #123", 8: "Closes #123"}
        )
        self.assertEqual(len(linked), 2)
        self.assertEqual([pr["linked_issue_numbers"] for pr in linked], [[123], [123]])
        self.assertEqual(issue_linked["linked_prs"], [7, 8])
        self.assertEqual(issue_unlinked["linked_prs"], [])

    def test_extract_refs_fixes_123(self):
        self.assertEqual(fetch.extract_issue_refs("Fixes #123"), [123])
        self.assertEqual(fetch.extract_issue_refs("Fixes #123."), [123])

    def test_extract_refs_empty_or_missing_text(self):
        self.assertEqual(fetch.extract_issue_refs(""), [])
        self.assertEqual(fetch.extract_issue_refs(None), [])


class TestRepoTable(unittest.TestCase):
    def test_tracked_issues_url(self):
        url = fetch.tracked_issues_url("owner/a")
        self.assertTrue(url.startswith("https://github.com/owner/a/issues?q="))
        self.assertIn("good", url)
        self.assertIn("help", url)

    def test_build_rows_sorted_by_count_descending(self):
        repos = ["owner/b", "owner/a"]
        meta = {"owner/a": {"language": "Python", "stars": 5}}
        counts = {"owner/a": 3}
        pr_counts = {"owner/a": 1}
        rows = fetch.build_repo_rows(repos, meta, counts, pr_counts)
        self.assertEqual([r["repo"] for r in rows], ["owner/a", "owner/b"])
        self.assertEqual(rows[0]["language"], "Python")
        self.assertEqual(rows[0]["count"], 3)
        self.assertEqual(rows[0]["pr_count"], 1)
        self.assertEqual(rows[1]["language"], "-")
        self.assertEqual(rows[1]["count"], 0)
        self.assertEqual(rows[1]["pr_count"], 0)

    def test_build_rows_ties_keep_repo_order(self):
        repos = ["owner/c", "owner/a", "owner/b"]
        meta = {}
        counts = {"owner/c": 2, "owner/a": 2, "owner/b": 5}
        rows = fetch.build_repo_rows(repos, meta, counts, {})
        self.assertEqual([r["repo"] for r in rows], ["owner/b", "owner/c", "owner/a"])

    def test_build_rows_does_not_change_input_order(self):
        repos = ["owner/b", "owner/a"]
        counts = {"owner/a": 3}
        fetch.build_repo_rows(repos, {}, counts, {})
        self.assertEqual(repos, ["owner/b", "owner/a"])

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
        self.assertIn(
            "| Repository | Language | Stars | Open issues | Open linked PRs | Last updated |",
            table,
        )
        self.assertIn("[owner/a](https://github.com/owner/a)", table)
        self.assertIn("| Python | 10 | [2](https://github.com/owner/a/issues?q=x) | 1 |", table)

    def test_last_updated_uses_existing_metadata_and_handles_missing_dates(self):
        repos = ["owner/a", "owner/b"]
        meta = {}
        with patch.object(
            fetch,
            "api_get",
            side_effect=[
                {"language": "Python", "pushed_at": "2026-12-04T10:30:00Z"},
                [],
                [],
                {"language": "Go", "pushed_at": None},
                [],
                [],
            ],
        ) as api:
            for repo in repos:
                meta[repo] = {}
                fetch.fetch_repo_issues(repo, None, metadata_out=meta[repo])
        self.assertEqual(api.call_count, 6)

        lines = fetch.render_repo_table(fetch.build_repo_rows(repos, meta, {}, {})).splitlines()
        self.assertTrue(lines[0].endswith("| Last updated |"))
        self.assertTrue(lines[2].endswith("| 2026-12-04 |"))
        self.assertTrue(lines[3].endswith("| - |"))

    def test_render_table_keeps_sorted_order(self):
        rows = [
            {
                "repo": "owner/big",
                "language": "Python",
                "count": 10,
                "stars": 1,
                "pr_count": 0,
                "url": "https://github.com/owner/big/issues?q=x",
            },
            {
                "repo": "owner/small",
                "language": "Python",
                "count": 2,
                "stars": 1,
                "pr_count": 0,
                "url": "https://github.com/owner/small/issues?q=x",
            },
        ]
        table = fetch.render_repo_table(rows)
        self.assertLess(table.index("[owner/big]"), table.index("[owner/small]"))
        self.assertLess(table.index("[10]("), table.index("[2]("))

    def test_update_readme_table(self):
        readme = (
            "# Title\n\n<!-- BEGIN REPOS -->\n\nold table\n\n<!-- END REPOS -->\n\nMore text.\n"
        )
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
            {
                "repo": "owner/py-a",
                "language": "Python",
                "count": 3,
                "stars": 1,
                "pr_count": 0,
                "url": "u",
            },
            {
                "repo": "owner/py-b",
                "language": "Python",
                "count": 2,
                "stars": 1,
                "pr_count": 0,
                "url": "u",
            },
            {
                "repo": "owner/go-a",
                "language": "Go",
                "count": 4,
                "stars": 1,
                "pr_count": 0,
                "url": "u",
            },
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
            {
                "repo": "owner/a",
                "language": "Rust",
                "count": 3,
                "stars": 0,
                "pr_count": 0,
                "url": "u",
            },
            {
                "repo": "owner/b",
                "language": "Go",
                "count": 3,
                "stars": 0,
                "pr_count": 0,
                "url": "u",
            },
            {
                "repo": "owner/c",
                "language": "Python",
                "count": 10,
                "stars": 0,
                "pr_count": 0,
                "url": "u",
            },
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
            {
                "repo": "owner/a",
                "language": "Python",
                "count": 0,
                "stars": 0,
                "pr_count": 0,
                "url": "u",
            },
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
            readme_file.write_text("# Title\n\n<!-- BEGIN REPOS -->\n\nold\n\n<!-- END REPOS -->\n")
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


class TestLastRefreshed(unittest.TestCase):
    def test_format_last_refreshed_iso_with_z(self):
        self.assertEqual(
            fetch.format_last_refreshed("2026-12-04T03:25:00.123456Z"),
            "Last refreshed: 2026-12-04 03:25 UTC",
        )

    def test_format_last_refreshed_offset_converted_to_utc(self):
        self.assertEqual(
            fetch.format_last_refreshed("2026-12-04T05:25:00+02:00"),
            "Last refreshed: 2026-12-04 03:25 UTC",
        )

    def test_format_last_refreshed_unparseable_shown_as_is(self):
        self.assertEqual(
            fetch.format_last_refreshed("not-a-timestamp"),
            "Last refreshed: not-a-timestamp",
        )

    def test_update_readme_table_writes_line_under_table(self):
        readme = (
            "# Title\n\n<!-- BEGIN REPOS -->\n\nold table\n\n<!-- END REPOS -->\n\nMore text.\n"
        )
        updated = fetch.update_readme_table(
            readme, "| new | table |", "2026-12-04T03:25:00.123456Z"
        )
        self.assertIn("| new | table |", updated)
        self.assertIn("Last refreshed: 2026-12-04 03:25 UTC", updated)
        self.assertNotIn("old table", updated)
        self.assertIn("More text.", updated)
        # The line sits under the table, inside the markers.
        self.assertLess(
            updated.index("| new | table |"),
            updated.index("Last refreshed: 2026-12-04 03:25 UTC"),
        )
        self.assertLess(
            updated.index("Last refreshed: 2026-12-04 03:25 UTC"),
            updated.index("<!-- END REPOS -->"),
        )

    def test_update_readme_table_replaces_old_line_on_rerun(self):
        readme = (
            "# Title\n\n<!-- BEGIN REPOS -->\n\nold table\n\n<!-- END REPOS -->\n\nMore text.\n"
        )
        first = fetch.update_readme_table(readme, "| new | table |", "2026-12-04T03:25:00Z")
        second = fetch.update_readme_table(first, "| new | table |", "2026-12-05T06:56:32Z")
        self.assertIn("Last refreshed: 2026-12-05 06:56 UTC", second)
        self.assertNotIn("2026-12-04", second)
        self.assertEqual(second.count("Last refreshed:"), 1)

    def test_update_readme_table_without_timestamp_keeps_old_behaviour(self):
        readme = "# Title\n\n<!-- BEGIN REPOS -->\n\nold table\n\n<!-- END REPOS -->\n"
        updated = fetch.update_readme_table(readme, "| new | table |")
        self.assertIn("| new | table |", updated)
        self.assertNotIn("Last refreshed:", updated)

    def test_update_readme_table_missing_begin_marker_only(self):
        readme = "# Title\n\n<!-- END REPOS -->\n"
        self.assertEqual(fetch.update_readme_table(readme, "| new |"), readme)

    def test_update_readme_table_missing_end_marker_only(self):
        readme = "# Title\n\n<!-- BEGIN REPOS -->\n"
        self.assertEqual(fetch.update_readme_table(readme, "| new |"), readme)

    def test_update_readme_table_end_before_begin_is_unchanged(self):
        readme = "<!-- END REPOS -->\n\n<!-- BEGIN REPOS -->\n"
        self.assertEqual(fetch.update_readme_table(readme, "| new |"), readme)

    def test_update_readme_table_inserts_into_empty_markers(self):
        readme = "# Title\n\n<!-- BEGIN REPOS -->\n<!-- END REPOS -->\n\nMore text.\n"
        updated = fetch.update_readme_table(readme, "| new | table |")
        self.assertIn("| new | table |", updated)
        self.assertIn("More text.", updated)
        begin = updated.index("<!-- BEGIN REPOS -->")
        end = updated.index("<!-- END REPOS -->")
        self.assertGreater(updated.index("| new | table |"), begin)
        self.assertLess(updated.index("| new | table |"), end)

    def test_update_readme_table_twice_renders_table_once(self):
        readme = (
            "# Title\n\n<!-- BEGIN REPOS -->\n\nold table\n\n<!-- END REPOS -->\n\nMore text.\n"
        )
        table = fetch.render_repo_table(
            [
                {
                    "repo": "owner/a",
                    "language": "Python",
                    "count": 2,
                    "stars": 10,
                    "pr_count": 1,
                    "url": "https://github.com/owner/a/issues?q=x",
                }
            ]
        )
        updated = fetch.update_readme_table(readme, table)
        updated = fetch.update_readme_table(updated, table)
        self.assertEqual(updated.count(table), 1)
        self.assertEqual(updated.count("<!-- BEGIN REPOS -->"), 1)
        self.assertEqual(updated.count("<!-- END REPOS -->"), 1)
        self.assertNotIn("old table", updated)

    def test_build_rows_no_language_no_issues(self):
        rows = fetch.build_repo_rows(
            ["owner/a"],
            {"owner/a": {"language": None, "stars": 0}},
            {},
            {},
        )
        self.assertEqual(rows[0]["language"], "-")
        self.assertEqual(rows[0]["count"], 0)
        self.assertEqual(rows[0]["stars"], 0)
        self.assertEqual(rows[0]["pr_count"], 0)

    def test_render_table_no_language_no_issues(self):
        rows = fetch.build_repo_rows(
            ["owner/a"],
            {"owner/a": {"language": None, "stars": 0}},
            {},
            {},
        )
        table = fetch.render_repo_table(rows)
        self.assertIn(
            "| [owner/a](https://github.com/owner/a) | - | 0 | "
            "[0](https://github.com/owner/a/issues?q=",
            table,
        )
        self.assertIn("| 0 |", table)

    def test_render_table_no_rows_is_header_only(self):
        table = fetch.render_repo_table([])
        self.assertEqual(
            table,
            "| Repository | Language | Stars | Open issues | Open linked PRs | Last updated |\n"
            "| --- | --- | ---: | ---: | ---: | --- |",
        )

    def test_table_pipeline_end_to_end(self):
        readme = "# Title\n\n<!-- BEGIN REPOS -->\n<!-- END REPOS -->\n"
        rows = fetch.build_repo_rows(
            ["owner/a", "owner/b"],
            {"owner/a": {"language": "Python", "stars": 5}},
            {"owner/a": 3},
            {"owner/a": 1},
        )
        updated = fetch.update_readme_table(readme, fetch.render_repo_table(rows))
        self.assertIn("| [owner/a](https://github.com/owner/a) | Python | 5 |", updated)
        self.assertIn("| [owner/b](https://github.com/owner/b) | - | 0 |", updated)
        self.assertLess(updated.index("[owner/a]"), updated.index("[owner/b]"))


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
