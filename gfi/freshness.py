"""Reject generated issue data older than seven days."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def check_freshness(data: dict, now: datetime | None = None) -> None:
    if not isinstance(data, dict) or not isinstance(data.get('generated_at'), str):
        raise ValueError('generated_at must be a timestamp string')
    timestamp = datetime.fromisoformat(data['generated_at'].replace('Z', '+00:00'))
    if timestamp.tzinfo is None:
        raise ValueError('generated_at must include a timezone')
    age = (now or datetime.now(timezone.utc)) - timestamp
    if age < timedelta(0):
        raise ValueError('generated_at is in the future')
    if age > timedelta(days=7):
        raise ValueError('issue data is older than 7 days; run python -m gfi.fetch')


def main() -> int:
    try:
        check_freshness(json.loads(Path('data/issues.json').read_text(encoding='utf-8')))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'Data freshness check failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
