"""Parses human-readable time strings into absolute datetimes, and formats
human-readable durations/countdowns.

Pure functions only -- no I/O, no global state -- so they're trivial to
unit test exhaustively, including edge cases.
"""
from __future__ import annotations

from datetime import datetime, timedelta

# Tried in order. %I is 12-hour (01-12, requires %p), %H is 24-hour (00-23).
_FORMATS = [
    "%I:%M %p",  # 7:30 AM
    "%I:%M%p",   # 7:30AM
    "%I %p",     # 7 AM
    "%I%p",      # 7AM
    "%H:%M",     # 19:45 / 07:30
    "%H",        # 19
]


def parse_time(text: str, now: datetime | None = None) -> datetime:
    """Parse a human time-of-day string and resolve it to the *next*
    absolute occurrence: today if that time hasn't passed yet, otherwise
    tomorrow.

    Accepts both 24-hour ("14:30", "7:05") and 12-hour ("2:30 PM", "7am",
    "7:05 AM") forms, case-insensitive, with or without a space before
    AM/PM.

    Raises ValueError with a human-readable message if `text` can't be
    understood as a time of day.
    """
    if now is None:
        now = datetime.now()

    cleaned = text.strip()
    if not cleaned:
        raise ValueError(f"could not understand time {text!r}. Try formats like '7:30 AM' or '19:45'.")

    normalized = cleaned.upper()

    parsed_time = None
    for fmt in _FORMATS:
        try:
            parsed_time = datetime.strptime(normalized, fmt)
            break
        except ValueError:
            continue

    if parsed_time is None:
        raise ValueError(
            f"could not understand time {text!r}. Try formats like '7:30 AM' or '19:45'."
        )

    candidate = now.replace(
        hour=parsed_time.hour,
        minute=parsed_time.minute,
        second=0,
        microsecond=0,
    )

    if candidate <= now:
        candidate += timedelta(days=1)

    return candidate


def format_duration(delta: timedelta) -> str:
    """Human string for a non-negative timedelta magnitude, e.g. '11m',
    '9h 12m', or 'less than a minute'. No sign/direction -- callers wrap
    this with 'in ...' or '... ago' as needed.
    """
    total_seconds = int(delta.total_seconds())
    if total_seconds < 60:
        return "less than a minute"
    hours, remainder = divmod(total_seconds, 3600)
    minutes = remainder // 60
    if hours and minutes:
        return f"{hours}h {minutes}m"
    if hours:
        return f"{hours}h"
    return f"{minutes}m"


def format_delta(now: datetime, target: datetime) -> str:
    """'in 11m' / 'in 9h 12m' style string for how far `target` is after
    `now`. Assumes target >= now.
    """
    return f"in {format_duration(target - now)}"
