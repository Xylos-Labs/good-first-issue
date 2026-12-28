import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from gfi.freshness import check_freshness, main

class FreshnessTests(unittest.TestCase):
    def test_seven_day_boundary(self):
        now = datetime(2026, 12, 8, tzinfo=timezone.utc)
        for days in (0, 7):
            check_freshness({'generated_at': (now - timedelta(days=days)).isoformat()}, now)
        with self.assertRaisesRegex(ValueError, 'older than 7 days'):
            check_freshness({'generated_at': (now - timedelta(days=7, seconds=1)).isoformat()}, now)

    def test_invalid_and_future_timestamps(self):
        now = datetime(2026, 12, 8, tzinfo=timezone.utc)
        for value in ('bad', '2026-12-08', '2026-12-09T00:00:00Z'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_freshness({'generated_at': value}, now)

    def test_invalid_data_reports_a_single_cli_error(self):
        for payload in ('[]', '{}', '{"generated_at": null}', '{"generated_at": 123}'):
            with self.subTest(payload=payload):
                stderr = io.StringIO()
                with patch('gfi.freshness.Path.read_text', return_value=payload), redirect_stderr(stderr):
                    self.assertEqual(main(), 1)
                self.assertEqual(
                    stderr.getvalue().splitlines(),
                    ['Data freshness check failed: generated_at must be a timestamp string'],
                )
