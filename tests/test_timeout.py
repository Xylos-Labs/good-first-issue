import unittest
from unittest.mock import MagicMock, patch

from gfi.fetch import api_get, fetch_repo_issues


class TimeoutTests(unittest.TestCase):
    def test_api_get_passes_a_timeout(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b"{}"
        with patch(
            "gfi.fetch.urllib.request.urlopen", return_value=response
        ) as urlopen:
            self.assertEqual(api_get("https://api.github.com/repos/a/b", None), {})
        self.assertEqual(urlopen.call_args.kwargs.get("timeout"), 30)

    def test_timeout_is_reported_as_a_failed_repo(self):
        with patch(
            "gfi.fetch.urllib.request.urlopen",
            side_effect=TimeoutError("timed out"),
        ):
            issues, language, stars, error = fetch_repo_issues("a/b", None)
        self.assertEqual(issues, [])
        self.assertIsNone(language)
        self.assertEqual(stars, 0)
        self.assertIn("network error on repo metadata", error)
        self.assertIn("timed out", error)


if __name__ == "__main__":
    unittest.main()
