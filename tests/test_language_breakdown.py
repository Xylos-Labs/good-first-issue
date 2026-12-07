"""Tests for the per-language breakdown (issue #8). Stdlib unittest, no network."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gfi import fetch  # noqa: E402


def repo_row(repo, language, count, stars=0, pr_count=0):
    return {
        "repo": repo,
        "language": language,
        "count": count,
        "stars": stars,
        "pr_count": pr_count,
        "url": f"https://github.com/{repo}/issues?q=x",
    }


class TestLanguageBreakdown(unittest.TestCase):
    def test_build_rows_aggregates_repos_and_issues(self):
        rows = [
            repo_row("owner/a", "Python", 5),
            repo_row("owner/b", "Python", 3),
            repo_row("owner/c", "Go", 10),
        ]
        result = fetch.build_language_rows(rows)
        self.assertEqual(
            result,
            [
                {"language": "Go", "repos": 1, "issues": 10},
                {"language": "Python", "repos": 2, "issues": 8},
            ],
        )

    def test_build_rows_groups_missing_language_under_dash(self):
        rows = [
            repo_row("owner/a", "-", 1),
            repo_row("owner/b", "-", 0),
            repo_row("owner/c", "Python", 2),
        ]
        result = fetch.build_language_rows(rows)
        dash = [r for r in result if r["language"] == "-"]
        self.assertEqual(dash, [{"language": "-", "repos": 2, "issues": 1}])

    def test_build_rows_sorts_by_issues_then_repos_then_language(self):
        rows = [
            repo_row("owner/a", "Ruby", 0),
            repo_row("owner/b", "Kotlin", 0),
            repo_row("owner/c", "Rust", 3),
            repo_row("owner/d", "Java", 3),
            repo_row("owner/e", "Java", 1),
        ]
        result = fetch.build_language_rows(rows)
        self.assertEqual(
            [r["language"] for r in result],
            ["Java", "Rust", "Kotlin", "Ruby"],
        )

    def test_totals_match_repo_rows(self):
        rows = [
            repo_row("owner/a", "Python", 5),
            repo_row("owner/b", "-", 0),
            repo_row("owner/c", "Go", 7),
        ]
        result = fetch.build_language_rows(rows)
        self.assertEqual(sum(r["repos"] for r in result), len(rows))
        self.assertEqual(sum(r["issues"] for r in result), sum(r["count"] for r in rows))

    def test_render_language_table(self):
        rows = [
            {"language": "Python", "repos": 12, "issues": 400},
            {"language": "TypeScript", "repos": 6, "issues": 320},
        ]
        table = fetch.render_language_table(rows)
        self.assertEqual(
            table,
            "| Language | Repos | Open issues |\n"
            "| --- | ---: | ---: |\n"
            "| Python | 12 | 400 |\n"
            "| TypeScript | 6 | 320 |",
        )

    def test_update_readme_language_table(self):
        readme = (
            "# Title\n\n<!-- BEGIN LANGUAGES -->\n\nold table\n\n"
            "<!-- END LANGUAGES -->\n\nMore text.\n"
        )
        updated = fetch.update_readme_language_table(readme, "| new | table |")
        self.assertIn("| new | table |", updated)
        self.assertNotIn("old table", updated)
        self.assertIn("More text.", updated)
        self.assertIn("<!-- BEGIN LANGUAGES -->", updated)
        self.assertIn("<!-- END LANGUAGES -->", updated)

    def test_update_readme_language_table_missing_markers(self):
        readme = "# Title\n\nNo markers here.\n"
        self.assertEqual(fetch.update_readme_language_table(readme, "| new |"), readme)

    def test_update_readme_section_leaves_other_section_alone(self):
        readme = (
            "<!-- BEGIN REPOS -->\n\nrepos\n\n<!-- END REPOS -->\n\n"
            "<!-- BEGIN LANGUAGES -->\n\nold\n\n<!-- END LANGUAGES -->\n"
        )
        updated = fetch.update_readme_language_table(readme, "| lang |")
        self.assertIn("repos", updated)
        self.assertIn("| lang |", updated)
        self.assertNotIn("\nold\n", updated)


class TestMainLanguageSection(unittest.TestCase):
    def test_main_writes_language_table(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repos_file = root / "repositories.txt"
            repos_file.write_text("owner/a\nowner/b\n")
            issues_file = root / "issues.json"
            prs_file = root / "pull_requests.json"
            readme_file = root / "README.md"
            readme_file.write_text(
                "# T\n\n<!-- BEGIN REPOS -->\n\nold repos\n\n<!-- END REPOS -->\n\n"
                "## Issues by language\n\n<!-- BEGIN LANGUAGES -->\n\nold lang\n\n"
                "<!-- END LANGUAGES -->\n"
            )
            python_issue = {
                "repo": "owner/a",
                "number": 1,
                "title": "t",
                "url": "u",
                "labels": [],
                "matched_labels": ["good first issue"],
                "created_at": "2026-12-01T00:00:00Z",
                "author": "a",
                "language": "Python",
                "stars": 1,
                "linked_prs": [],
            }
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
                        ([python_issue], "Python", 1, ""),
                        ([], None, 0, ""),
                    ],
                ),
                patch.object(fetch, "fetch_repo_prs", return_value=([], {}, "")),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(fetch.main([]), 0)
            updated = readme_file.read_text()
            self.assertIn("[owner/a](https://github.com/owner/a)", updated)
            self.assertIn("| Python | 1 | 1 |", updated)
            self.assertIn("| - | 1 | 0 |", updated)
            self.assertNotIn("old repos", updated)
            self.assertNotIn("old lang", updated)


if __name__ == "__main__":
    unittest.main()
