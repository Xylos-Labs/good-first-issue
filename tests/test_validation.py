import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gfi import fetch


class ValidationTests(unittest.TestCase):
    def test_all_bad_entries_are_reported(self):
        with self.assertRaises(ValueError) as error:
            fetch.parse_repo_list(
                "owner/good\nnot a repo\ngithub.com/owner/repo\nhttps://github.com/o/r\n"
            )
        for bad in ("not a repo", "github.com/owner/repo", "https://github.com/o/r"):
            self.assertIn(bad, str(error.exception))

    def test_invalid_input_fails_before_fetching(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "repositories.txt"
            path.write_text("invalid repo\n")
            with (
                patch.object(fetch, "REPOS_FILE", path),
                patch.object(fetch, "api_get") as get,
                contextlib.redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(fetch.main([]), 1)
                get.assert_not_called()
                self.assertIn("invalid repo", err.getvalue())
