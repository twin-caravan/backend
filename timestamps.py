"""UTC timestamps used by sessions and records."""

from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()
