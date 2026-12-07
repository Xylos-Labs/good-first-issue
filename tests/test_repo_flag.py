"""Tests for the --repo flag of gfi.fetch. Stdlib unittest, no network."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gfi import fetch


def make_issue(repo, number, created_at, title="Issue"):
    return {
        "repo": repo,
        "number": number,
        "title": title,
        "url": f"https://github.com/{repo}/issues/{number}",
        "labels": ["good first issue"],
        "matched_labels": ["good first issue"],
        "created_at": created_at,
        "author": "someone",
        "language": "Python" if repo == "owner/a" else "Go",
        "stars": 5 if repo == "owner/a" else 7,
        "linked_prs": [],
    }


def make_pr(repo, pr_number, linked_body=""):
    return {
        "repo": repo,
        "pr_number": pr_number,
        "pr_title": "Fix something",
        "pr_url": f"https://github.com/{repo}/pull/{pr_number}",
        "author": "someone",
        "state": "open",
        "linked_issue_numbers": [],
    }


def make_readme(rows):
    table = fetch.render_repo_table(rows)
    return (
        "# Title\n\n<!-- BEGIN REPOS -->\n\n"
        + table
        + "\n\n<!-- END REPOS -->\n\nMore text.\n"
    )


def row_for(repo, language, stars, count, pr_count):
    return {
        "repo": repo,
        "language": language,
        "stars": stars,
        "count": count,
        "pr_count": pr_count,
        "url": fetch.tracked_issues_url(repo),
    }


class RepoFlagTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repos_file = self.root / "repositories.txt"
        self.repos_file.write_text("owner/a\nowner/b\n")
        self.issues_file = self.root / "issues.json"
        self.prs_file = self.root / "pull_requests.json"
        self.readme_file = self.root / "README.md"
        self.old_issue_a = make_issue("owner/a", 1, "2026-01-01T00:00:00Z")
        self.old_issue_b = make_issue("owner/b", 2, "2026-01-02T00:00:00Z")
        self.old_pr_a = make_pr("owner/a", 3)
        self.old_pr_b = make_pr("owner/b", 4)
        self.issues_file.write_text(
            json.dumps(
                {
                    "generated_at": "2026-01-03T00:00:00Z",
                    "labels_tracked": fetch.LABELS,
                    "repos_tracked": 2,
                    "repos_failed": ["owner/c"],
                    "repo_failure_reasons": {"owner/c": "HTTP 404 on repo metadata"},
                    "issue_count": 2,
                    "issues": [self.old_issue_b, self.old_issue_a],
                    "repo_notes": {"owner/b": ["archived"]},
                },
                indent=2,
            )
            + "\n"
        )
        self.prs_file.write_text(
            json.dumps(
                {
                    "generated_at": "2026-01-03T00:00:00Z",
                    "repos_tracked": 2,
                    "pr_count": 2,
                    "pull_requests": [self.old_pr_a, self.old_pr_b],
                },
                indent=2,
            )
            + "\n"
        )
        self.old_readme = make_readme(
            [
                row_for("owner/a", "Python", 5, 1, 1),
                row_for("owner/b", "Go", 7, 1, 0),
            ]
        )
        self.readme_file.write_text(self.old_readme)
        self.new_issue_a = make_issue("owner/a", 10, "2026-12-01T00:00:00Z", "New issue")
        self.new_issue_a["stars"] = 99
        self.new_pr_a = make_pr("owner/a", 7)

    def tearDown(self):
        self.tmp.cleanup()

    def _patches(self):
        return (
            patch.object(fetch, "REPOS_FILE", self.repos_file),
            patch.object(fetch, "ISSUES_FILE", self.issues_file),
            patch.object(fetch, "PRS_FILE", self.prs_file),
            patch.object(fetch, "README_FILE", self.readme_file),
            patch.dict(os.environ, {"GITHUB_TOKEN": "test"}),
            patch.object(fetch, "fetch_manual_pr_links", return_value={}),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        )

    def _fake_fetchers(self, issues_map, prs_map=None):
        def fake_issues(repo, token, notes_out=None, metadata_out=None):
            return issues_map[repo]

        def fake_prs(repo, token):
            if prs_map is None:
                return [], {}, ""
            return prs_map[repo]

        return fake_issues, fake_prs

    def run_main(self, argv, issues_map, prs_map=None):
        fake_issues, fake_prs = self._fake_fetchers(issues_map, prs_map)
        patches = list(self._patches())
        patches.append(patch.object(fetch, "fetch_repo_issues", side_effect=fake_issues))
        patches.append(patch.object(fetch, "fetch_repo_prs", side_effect=fake_prs))
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            return fetch.main(argv)

    def test_single_repo_replaces_only_that_repo(self):
        issues_map = {"owner/a": ([self.new_issue_a], "Python", 99, "")}
        prs_map = {"owner/a": ([self.new_pr_a], {7: "Fixes #10"}, "")}
        self.assertEqual(
            self.run_main(["--repo", "owner/a"], issues_map, prs_map), 0
        )
        data = json.loads(self.issues_file.read_text())
        self.assertEqual(data["repos_tracked"], 2)
        self.assertEqual(data["issue_count"], 2)
        self.assertEqual(data["repos_failed"], ["owner/c"])
        self.assertEqual(
            data["repo_failure_reasons"], {"owner/c": "HTTP 404 on repo metadata"}
        )
        self.assertEqual(data["repo_notes"], {"owner/b": ["archived"]})
        by_repo = {issue["repo"]: issue for issue in data["issues"]}
        self.assertEqual(by_repo["owner/b"], self.old_issue_b)
        self.assertEqual(by_repo["owner/a"], {**self.new_issue_a, "linked_prs": [7]})
        pr_data = json.loads(self.prs_file.read_text())
        self.assertEqual(pr_data["pr_count"], 2)
        by_repo_pr = {pr["repo"]: pr for pr in pr_data["pull_requests"]}
        self.assertEqual(by_repo_pr["owner/b"], self.old_pr_b)
        self.assertEqual(
            by_repo_pr["owner/a"]["linked_issue_numbers"], [10]
        )
        new_readme = self.readme_file.read_text()
        old_row_b = fetch.render_repo_row(row_for("owner/b", "Go", 7, 1, 0))
        self.assertIn(old_row_b, new_readme)
        new_row_a = fetch.render_repo_row(row_for("owner/a", "Python", 99, 1, 1))
        self.assertIn(new_row_a, new_readme)
        self.assertNotIn(
            fetch.render_repo_row(row_for("owner/a", "Python", 5, 1, 1)),
            new_readme,
        )
        self.assertIn("More text.", new_readme)

    def test_repeatable_flag_fetches_each_named_repo(self):
        new_issue_b = make_issue("owner/b", 20, "2026-12-02T00:00:00Z", "New B")
        issues_map = {
            "owner/a": ([self.new_issue_a], "Python", 99, ""),
            "owner/b": ([new_issue_b], "Go", 8, ""),
        }
        with (
            patch.object(fetch, "REPOS_FILE", self.repos_file),
            patch.object(fetch, "ISSUES_FILE", self.issues_file),
            patch.object(fetch, "PRS_FILE", self.prs_file),
            patch.object(fetch, "README_FILE", self.readme_file),
            patch.dict(os.environ, {"GITHUB_TOKEN": "test"}),
            patch.object(fetch, "fetch_manual_pr_links", return_value={}),
            patch.object(
                fetch,
                "fetch_repo_issues",
                side_effect=lambda repo, token, notes_out=None, metadata_out=None: issues_map[repo],
            ) as mock_issues,
            patch.object(fetch, "fetch_repo_prs", return_value=([], {}, "")),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(
                fetch.main(["--repo", "owner/a", "--repo", "owner/b"]), 0
            )
        fetched = [c.args[0] for c in mock_issues.call_args_list]
        self.assertEqual(fetched, ["owner/a", "owner/b"])
        data = json.loads(self.issues_file.read_text())
        self.assertEqual(
            {issue["number"] for issue in data["issues"]}, {10, 20}
        )

    def test_multiple_names_after_one_flag(self):
        issues_map = {
            "owner/a": ([self.new_issue_a], "Python", 99, ""),
            "owner/b": ([make_issue("owner/b", 20, "2026-12-02T00:00:00Z")], "Go", 8, ""),
        }
        with (
            patch.object(fetch, "REPOS_FILE", self.repos_file),
            patch.object(fetch, "ISSUES_FILE", self.issues_file),
            patch.object(fetch, "PRS_FILE", self.prs_file),
            patch.object(fetch, "README_FILE", self.readme_file),
            patch.dict(os.environ, {"GITHUB_TOKEN": "test"}),
            patch.object(fetch, "fetch_manual_pr_links", return_value={}),
            patch.object(
                fetch,
                "fetch_repo_issues",
                side_effect=lambda repo, token, notes_out=None, metadata_out=None: issues_map[repo],
            ) as mock_issues,
            patch.object(fetch, "fetch_repo_prs", return_value=([], {}, "")),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(fetch.main(["--repo", "owner/a", "owner/b"]), 0)
        fetched = [c.args[0] for c in mock_issues.call_args_list]
        self.assertEqual(fetched, ["owner/a", "owner/b"])

    def test_unknown_repo_errors_and_writes_nothing(self):
        before = (
            self.issues_file.read_text(),
            self.prs_file.read_text(),
            self.readme_file.read_text(),
        )
        with (
            patch.object(fetch, "REPOS_FILE", self.repos_file),
            patch.object(fetch, "ISSUES_FILE", self.issues_file),
            patch.object(fetch, "PRS_FILE", self.prs_file),
            patch.object(fetch, "README_FILE", self.readme_file),
            patch.dict(os.environ, {"GITHUB_TOKEN": "test"}),
            patch.object(fetch, "fetch_repo_issues") as mock_issues,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            self.assertEqual(fetch.main(["--repo", "owner/nope"]), 2)
        mock_issues.assert_not_called()
        self.assertIn("unknown repo", err.getvalue())
        self.assertIn("owner/nope", err.getvalue())
        after = (
            self.issues_file.read_text(),
            self.prs_file.read_text(),
            self.readme_file.read_text(),
        )
        self.assertEqual(before, after)

    def test_repo_name_match_is_case_insensitive(self):
        issues_map = {"owner/a": ([self.new_issue_a], "Python", 99, "")}
        self.assertEqual(self.run_main(["--repo", "Owner/A"], issues_map), 0)
        data = json.loads(self.issues_file.read_text())
        self.assertEqual(
            {issue["number"] for issue in data["issues"]}, {2, 10}
        )

    def test_failed_refresh_keeps_old_entries(self):
        issues_map = {"owner/a": ([], None, 0, "HTTP 404 on repo metadata")}
        self.assertEqual(self.run_main(["--repo", "owner/a"], issues_map), 0)
        data = json.loads(self.issues_file.read_text())
        by_repo = {issue["repo"]: issue for issue in data["issues"]}
        self.assertEqual(by_repo["owner/a"], self.old_issue_a)
        self.assertEqual(by_repo["owner/b"], self.old_issue_b)
        self.assertEqual(data["repos_failed"], ["owner/c", "owner/a"])
        self.assertEqual(
            data["repo_failure_reasons"]["owner/a"], "HTTP 404 on repo metadata"
        )
        self.assertEqual(self.readme_file.read_text(), self.old_readme)

    def test_dry_run_with_repo_writes_nothing(self):
        issues_map = {"owner/a": ([self.new_issue_a], "Python", 99, "")}
        before = (
            self.issues_file.read_text(),
            self.prs_file.read_text(),
            self.readme_file.read_text(),
        )
        self.assertEqual(
            self.run_main(["--dry-run", "--repo", "owner/a"], issues_map), 0
        )
        after = (
            self.issues_file.read_text(),
            self.prs_file.read_text(),
            self.readme_file.read_text(),
        )
        self.assertEqual(before, after)

    def test_single_repo_with_no_existing_data_files(self):
        self.issues_file.unlink()
        self.prs_file.unlink()
        issues_map = {"owner/a": ([self.new_issue_a], "Python", 99, "")}
        self.assertEqual(self.run_main(["--repo", "owner/a"], issues_map), 0)
        data = json.loads(self.issues_file.read_text())
        self.assertEqual(data["repos_tracked"], 2)
        self.assertEqual(data["issue_count"], 1)
        self.assertEqual([i["repo"] for i in data["issues"]], ["owner/a"])
        pr_data = json.loads(self.prs_file.read_text())
        self.assertEqual(pr_data["pull_requests"], [])


class UpdateReadmeRowsTests(unittest.TestCase):
    def test_replaces_only_the_given_row(self):
        readme = make_readme(
            [
                row_for("owner/a", "Python", 5, 1, 1),
                row_for("owner/b", "Go", 7, 1, 0),
            ]
        )
        updated = fetch.update_readme_rows(
            readme,
            [row_for("owner/a", "Python", 99, 3, 2)],
            ["owner/a", "owner/b"],
        )
        self.assertIn(
            fetch.render_repo_row(row_for("owner/a", "Python", 99, 3, 2)), updated
        )
        self.assertIn(
            fetch.render_repo_row(row_for("owner/b", "Go", 7, 1, 0)), updated
        )
        self.assertNotIn(
            fetch.render_repo_row(row_for("owner/a", "Python", 5, 1, 1)), updated
        )

    def test_inserts_missing_row_in_repo_order(self):
        readme = make_readme([row_for("owner/a", "Python", 5, 1, 1)])
        updated = fetch.update_readme_rows(
            readme,
            [row_for("owner/b", "Go", 7, 2, 0)],
            ["owner/a", "owner/b"],
        )
        lines = updated.split("\n")
        row_a = lines.index(fetch.render_repo_row(row_for("owner/a", "Python", 5, 1, 1)))
        row_b = lines.index(fetch.render_repo_row(row_for("owner/b", "Go", 7, 2, 0)))
        self.assertEqual(row_b, row_a + 1)

    def test_missing_markers_returns_text_unchanged(self):
        readme = "# Title\n\nNo markers here.\n"
        self.assertEqual(
            fetch.update_readme_rows(
                readme, [row_for("owner/a", "Python", 1, 1, 0)], ["owner/a"]
            ),
            readme,
        )

    def test_load_json_payload_missing_or_invalid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(fetch.load_json_payload(root / "nope.json"), {})
            bad = root / "bad.json"
            bad.write_text("{not json")
            self.assertEqual(fetch.load_json_payload(bad), {})
            good = root / "good.json"
            good.write_text('{"issues": []}')
            self.assertEqual(fetch.load_json_payload(good), {"issues": []})


if __name__ == "__main__":
    unittest.main()
