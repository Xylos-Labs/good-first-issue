import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from gfi.fetch import api_get


class RetryTests(unittest.TestCase):
    def test_retry_after_then_success(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{}'
        error = HTTPError(
            'https://api.github.com/repos/a/b', 429, 'limited', {'Retry-After': '2'}, None
        )
        with (
            patch('gfi.fetch.urllib.request.urlopen', side_effect=[error, response]) as request,
            patch('gfi.fetch.time.sleep') as sleep,
        ):
            self.assertEqual(api_get(error.url, None), {})
        sleep.assert_called_once_with(2.0)
        self.assertEqual(request.call_count, 2)

    def test_bounded_backoff(self):
        error = HTTPError('https://api.github.com/repos/a/b', 403, 'limited', {}, None)
        with (
            patch('gfi.fetch.urllib.request.urlopen', side_effect=error) as request,
            patch('gfi.fetch.time.sleep') as sleep,
            self.assertRaises(HTTPError),
        ):
            api_get(error.url, None)
        self.assertEqual(request.call_count, 4)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [5, 10, 20])

    def test_not_found_is_not_retried(self):
        error = HTTPError('https://api.github.com/repos/a/b', 404, 'missing', {}, None)
        with (
            patch('gfi.fetch.urllib.request.urlopen', side_effect=error),
            patch('gfi.fetch.time.sleep') as sleep,
            self.assertRaises(HTTPError),
        ):
            api_get(error.url, None)
        sleep.assert_not_called()
