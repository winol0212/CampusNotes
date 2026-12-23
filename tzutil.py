"""
Timezone handling for CampusNotes
=================================

The college is in India but Render servers run in UTC, so server-local time
(``datetime.now()`` / ``date.today()``) is 5h30m behind the users' clocks.
That made notifications show e.g. 13:09 at 6:39 PM IST and timetable alerts
fire for a 1:15 PM class in the evening.  All date/time logic goes through
this module instead:

* Audit timestamps (``created_at``, ``submitted_at``, ``updated_at``) are
  stored as naive **UTC** in SQLite (the historical ``datetime.utcnow``
  defaults).  Display converts them to the app timezone with
  :func:`format_local` / the ``localdt`` Jinja filter.
* Wall-clock schedules are stored as the user typed them, in app-local time:
  timetable period times (``Time`` columns), assignment deadlines and note
  expiry (naive local datetimes from ``datetime-local`` inputs).  They are
  displayed as-is (``walldt`` filter) and compared against
  :func:`local_naive_now`, never against UTC.
* Plain dates (exam dates, study-session dates, flashcard due dates) are
  app-local calendar dates; "today" is :func:`local_today`.

The app timezone defaults to Asia/Kolkata and can be overridden with the
``APP_TIMEZONE`` environment variable (or ``TZ``).
"""
import os
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _load_tz():
    for name in (os.environ.get('APP_TIMEZONE'), os.environ.get('TZ'),
                 'Asia/Kolkata'):
        if name:
            try:
                return ZoneInfo(name)
            except (ZoneInfoNotFoundError, ValueError):
                continue
    return timezone.utc


APP_TZ = _load_tz()
UTC = timezone.utc


def utc_now():
    """Current instant, timezone-aware UTC."""
    return datetime.now(UTC)


def utc_naive_now():
    """Current instant as a naive UTC datetime (how audit columns are stored)."""
    return utc_now().replace(tzinfo=None)


def local_now():
    """Current instant in the app timezone, timezone-aware."""
    return datetime.now(APP_TZ)


def local_naive_now():
    """Current app-local wall time as a naive datetime.

    Use for timetable periods, assignment deadlines and note expiry, which
    are stored as naive local wall times.
    """
    return local_now().replace(tzinfo=None)


def local_today():
    """Today's date in the app timezone."""
    return local_now().date()


def to_local(dt):
    """Convert a stored datetime to an aware app-local datetime.

    Naive values are assumed to be UTC (audit timestamps); aware values are
    converted from their own timezone.  Plain dates pass through unchanged.
    """
    if dt is None or not isinstance(dt, datetime):
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(APP_TZ)


def local_date_of(dt):
    """App-local calendar date of a stored (naive-UTC) datetime."""
    converted = to_local(dt)
    return converted.date() if isinstance(converted, datetime) else converted


def format_local(dt, fmt='%d %b %Y, %I:%M %p'):
    """Format a stored naive-UTC datetime in app-local time (Jinja: localdt)."""
    if dt is None:
        return ''
    if isinstance(dt, datetime):
        return to_local(dt).strftime(fmt)
    return dt.strftime(fmt) if isinstance(dt, date) else str(dt)


def format_wall(dt, fmt='%d %b %Y, %I:%M %p'):
    """Format a naive local wall datetime as stored (Jinja: walldt).

    Deadlines and note expiry are entered and stored in app-local wall time,
    so they must NOT be shifted.
    """
    if dt is None:
        return ''
    return dt.strftime(fmt) if isinstance(dt, (datetime, date)) else str(dt)


def wall_to_utc_naive(dt):
    """Convert a naive app-local wall datetime to naive UTC (for storage)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=APP_TZ)
    return dt.astimezone(UTC).replace(tzinfo=None)


def timestamp_name():
    """App-local timestamp for uploaded filenames, e.g. 20261223184100."""
    return local_now().strftime('%Y%m%d%H%M%S')
