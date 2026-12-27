import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import MagicMock, patch

from gfi.fetch import api_get


class VerboseTests(unittest.TestCase):
    def test_success_logging_is_opt_in(self):
        for enabled in (False, True):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = b'{}'
            response.__enter__.return_value.status = 200
            output = io.StringIO()
            with (
                patch('gfi.fetch.VERBOSE', enabled),
                patch('gfi.fetch.urllib.request.urlopen', return_value=response),
                redirect_stderr(output),
            ):
                self.assertEqual(api_get('https://api.github.com/repos/a/b', None), {})
            self.assertEqual(bool(output.getvalue()), enabled)
            if enabled:
                self.assertIn('status=200', output.getvalue())

    def test_error_logged_and_preserved(self):
        output = io.StringIO()
        with (
            patch('gfi.fetch.VERBOSE', True),
            patch('gfi.fetch.urllib.request.urlopen', side_effect=TimeoutError('timed out')),
            redirect_stderr(output),
            self.assertRaises(TimeoutError),
        ):
            api_get('https://api.github.com/repos/a/b', None)
        self.assertIn('timed out', output.getvalue())
