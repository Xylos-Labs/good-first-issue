import unittest
import urllib.error
from unittest.mock import patch

from gfi import fetch


class PaginationTests(unittest.TestCase):
    def test_pages_and_label_deduplication(self):
        def get(url, token):
            if "/issues?" not in url:
                return {"language": "Python"}
            if "good%20first%20issue" in url:
                return (
                    [{"number": n} for n in (1, 2)]
                    if "page=1" in url
                    else [{"number": 3}]
                )
            return [{"number": 3}]

        with (
            patch.object(fetch, "PER_PAGE", 2),
            patch.object(fetch, "api_get", side_effect=get) as get_mock,
        ):
            issues, _, _, error = fetch.fetch_repo_issues("owner/repo", None)
        self.assertEqual(error, "")
        self.assertEqual([i["number"] for i in issues], [1, 2, 3])
        self.assertEqual(issues[-1]["matched_labels"], fetch.LABELS)
        self.assertEqual(get_mock.call_count, 4)

    def test_later_page_failure_keeps_earlier_results(self):
        def get(url, token):
            if "/issues?" not in url:
                return {}
            if "help%20wanted" in url:
                return []
            if "page=2" in url:
                raise urllib.error.HTTPError(url, 503, "unavailable", {}, None)
            return [{"number": 1}]

        with (
            patch.object(fetch, "PER_PAGE", 1),
            patch.object(fetch, "api_get", side_effect=get),
        ):
            issues, _, _, error = fetch.fetch_repo_issues("owner/repo", None)
        self.assertEqual(len(issues), 1)
        self.assertIn("503", error)
