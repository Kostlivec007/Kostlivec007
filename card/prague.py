"""Prague local time by the EU rule (no zoneinfo: Windows has no IANA database)."""
from datetime import datetime, timedelta, timezone


def last_sunday(year, month):
    """Last Sunday of March or October (both have 31 days)."""
    d = datetime(year, month, 31, 1, tzinfo=timezone.utc)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def to_prague(t):
    """Aware UTC datetime -> naive Prague wall time: UTC+2 from the last Sunday of March 01:00 UTC
    to the last Sunday of October 01:00 UTC, otherwise UTC+1."""
    t = t.astimezone(timezone.utc)
    summer = last_sunday(t.year, 3) <= t < last_sunday(t.year, 10)
    return (t + timedelta(hours=2 if summer else 1)).replace(tzinfo=None)
