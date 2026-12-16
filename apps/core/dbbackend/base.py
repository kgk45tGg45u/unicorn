"""Django's MySQL/MariaDB backend, with one change: the APP converts times between UTC and the local time zone.

Why: Django asks the database to do it with `CONVERT_TZ(time, 'UTC', 'Europe/Berlin')`. That works only if the
database server has its time zone tables loaded (a one-time load into the server's own `mysql` database, which
needs the database administrator). Without them it answers NULL, and every question like "everything from this
month" (`created_at__month=...`, `__date`, `TruncMonth`) silently finds nothing. Unicorn must run on the owner's
database as it is, so the conversion is worked out here, from Python's own time zone data (`zoneinfo`), and
sent to the database as a plain addition of seconds:

    DATE_ADD(time, INTERVAL CASE WHEN time < '2026-03-29 01:00:00' THEN 3600
                                 WHEN time < '2026-10-25 01:00:00' THEN 7200 ... END SECOND)

The dates of the changes (summer time on, summer time off) come from `zoneinfo`, so they are always the ones of
the time zone in the settings. Times are still stored in UTC (CLAUDE.md, "Time"). Only `DATE_ADD`, `CASE` and
`DATE` are used, which MySQL 8 and MariaDB 10.6+ both have.

The changes are listed for the years FIRST_YEAR to LAST_YEAR - 1. Before that the first offset is used and after
that the last one (standard time), which is wrong by an hour in summer: a test fails when the clock gets near it.
"""

from datetime import UTC, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.backends.mysql import base
from django.db.backends.mysql.operations import DatabaseOperations as MySQLDatabaseOperations
from django.db.backends.utils import split_tzname_delta

FIRST_YEAR = 2000
LAST_YEAR = 2100  # the changes are listed up to the end of the year before this one


def _offset_at(zone: ZoneInfo, epoch: int) -> int:
    return int(datetime.fromtimestamp(epoch, UTC).astimezone(zone).utcoffset().total_seconds())


@lru_cache(maxsize=16)
def utc_offsets(tzname: str):
    """(offset in seconds at the start, ((first second of a new offset, new offset), ...)) for a time zone name.

    The seconds are UTC, as 'YYYY-MM-DD HH:MM:SS'. Each change is searched day by day, then to the second.
    """
    zone = ZoneInfo(tzname)
    day = int(datetime(FIRST_YEAR, 1, 1, tzinfo=UTC).timestamp())
    end = int(datetime(LAST_YEAR, 1, 1, tzinfo=UTC).timestamp())
    first = current = _offset_at(zone, day)
    changes = []
    while day < end:
        following = day + 86400
        if _offset_at(zone, following) != current:
            low, high = day, following  # the offset at `low` is the old one, at `high` the new one
            while high - low > 1:
                middle = (low + high) // 2
                if _offset_at(zone, middle) == current:
                    low = middle
                else:
                    high = middle
            current = _offset_at(zone, high)
            changes.append((datetime.fromtimestamp(high, UTC).strftime("%Y-%m-%d %H:%M:%S"), current))
        day = following
    return first, tuple(changes)


class DatabaseOperations(MySQLDatabaseOperations):
    def _convert_sql_to_tz(self, sql, params, tzname):
        """`sql` is a time in UTC (as Django stores it); give back the same time in `tzname`."""
        if not tzname or not settings.USE_TZ or tzname == self.connection.timezone_name:
            return sql, params
        if self.connection.timezone_name != "UTC":  # Unicorn stores UTC; anything else is left to Django
            return super()._convert_sql_to_tz(sql, params, tzname)
        name, sign, offset = split_tzname_delta(tzname)
        if offset:  # a fixed offset such as "UTC+01:00"
            hours, minutes = (int(x) for x in offset.split(":")[:2])
            first, changes = (-1 if sign == "-" else 1) * (hours * 3600 + minutes * 60), ()
        elif name == "UTC":
            return sql, params
        else:
            first, changes = utc_offsets(name)
        if not changes:  # a zone that never changes: one fixed offset
            return (f"DATE_ADD({sql}, INTERVAL {first} SECOND)", params) if first else (sql, params)
        whens, previous = [], first
        for starts, new in changes:
            whens.append(f"WHEN {sql} < '{starts}' THEN {previous}")
            previous = new
        # every copy of `sql` brings its own copy of the parameters, in the same order as the copies
        return (
            f"DATE_ADD({sql}, INTERVAL CASE {' '.join(whens)} ELSE {previous} END SECOND)",
            tuple(params) * (len(changes) + 1),
        )


class DatabaseWrapper(base.DatabaseWrapper):
    ops_class = DatabaseOperations
