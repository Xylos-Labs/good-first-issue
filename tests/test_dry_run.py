import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gfi import fetch


class DryRunTests(unittest.TestCase):
    def test_dry_run_fetches_but_preserves_all_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repos = root / "repositories.txt"
            repos.write_text("owner/repo\n")
            outputs = [
                root / name
                for name in ("issues.json", "pull_requests.json", "README.md")
            ]
            for path in outputs:
                path.write_text("original contents")
            with (
                patch.object(fetch, "REPOS_FILE", repos),
                patch.object(fetch, "ISSUES_FILE", outputs[0]),
                patch.object(fetch, "PRS_FILE", outputs[1]),
                patch.object(fetch, "README_FILE", outputs[2]),
                patch.dict(os.environ, {"GITHUB_TOKEN": "test"}),
                patch.object(
                    fetch, "fetch_repo_issues", return_value=([], "Python", 1, "")
                ) as issues,
                patch.object(fetch, "fetch_repo_prs", return_value=([], {}, "")) as prs,
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                self.assertEqual(fetch.main(["--dry-run"]), 0)
                issues.assert_called_once()
                prs.assert_called_once()
                self.assertIn("Dry run", out.getvalue())
            self.assertEqual(
                [p.read_text() for p in outputs], ["original contents"] * 3
            )
