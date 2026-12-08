import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from gfi import fetch


class MissingRepoTests(unittest.TestCase):
    def test_404_is_recorded_and_other_repo_is_written(self):
        def get(url, token):
            if "/gone/repo" in url:
                raise urllib.error.HTTPError(url, 404, "not found", {}, None)
            if "/issues?" in url or "/pulls?" in url:
                return []
            return {"language": "Python", "stargazers_count": 1}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repos = root / "repositories.txt"
            repos.write_text("gone/repo\nhealthy/repo\n")
            issues = root / "issues.json"
            with (
                patch.object(fetch, "REPOS_FILE", repos),
                patch.object(fetch, "ISSUES_FILE", issues),
                patch.object(fetch, "PRS_FILE", root / "prs.json"),
                patch.object(fetch, "README_FILE", root / "README.md"),
                patch.dict(os.environ, {"GITHUB_TOKEN": "test"}),
                patch.object(fetch, "api_get", side_effect=get) as api,
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(fetch.main([]), 0)
                self.assertIn("gone/repo returned 404", err.getvalue())
                self.assertIn("renamed or deleted", err.getvalue())
                self.assertTrue(
                    any("/healthy/repo" in c.args[0] for c in api.call_args_list)
                )
            data = json.loads(issues.read_text())
            self.assertEqual(data["repos_failed"], ["gone/repo"])
            self.assertIn("404", data["repo_failure_reasons"]["gone/repo"])
            self.assertEqual(data["repos_tracked"], 2)
