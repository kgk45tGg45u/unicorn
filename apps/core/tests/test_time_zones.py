"""The app converts times to Berlin time itself, so the database server needs no time zone tables."""

import random
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

from apps.core.dbbackend import base
from apps.core.models import Job

BERLIN = ZoneInfo("Europe/Berlin")


def in_database(tzname, instant):
    """What the database answers when asked for `instant` (UTC) in `tzname`, through the app's own conversion."""
    sql, params = connection.ops._convert_sql_to_tz("%s", [instant.strftime("%Y-%m-%d %H:%M:%S")], tzname)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {sql}", params)
        answer = cursor.fetchone()[0]
    # Some servers answer with a date and time, others with text; the test compares dates and times.
    return datetime.strptime(answer, "%Y-%m-%d %H:%M:%S") if isinstance(answer, str) else answer


def local_naive(instant, zone=BERLIN):
    return instant.astimezone(zone).replace(tzinfo=None)


def test_the_database_backend_is_the_one_that_converts_times_itself():
    assert connection.vendor == "mysql"
    assert connection.settings_dict["ENGINE"] == "apps.core.dbbackend"


@pytest.mark.django_db
def test_no_database_time_zone_table_is_asked():
    sql, _ = connection.ops._convert_sql_to_tz("`created_at`", [], "Europe/Berlin")
    assert "CONVERT_TZ" not in sql and sql.startswith("DATE_ADD(`created_at`, INTERVAL CASE WHEN `created_at` <")


def test_the_changes_of_berlin_time_are_those_of_the_time_zone_data():
    first, changes = base.utc_offsets("Europe/Berlin")
    assert first == 3600  # 1 January 2000 is winter time
    assert [offset for _, offset in changes[:4]] == [7200, 3600, 7200, 3600]
    assert dict(changes)["2026-10-25 01:00:00"] == 3600 and dict(changes)["2026-03-29 01:00:00"] == 7200
    assert changes[0][0].startswith("2000-03-26") and changes[-1][0].startswith("2099-10-25")
    assert len(changes) == 200


def test_the_listed_years_reach_far_beyond_today():
    assert base.FIRST_YEAR <= 2020 and timezone.now().year + 50 < base.LAST_YEAR


@pytest.mark.django_db
def test_the_conversion_is_right_one_second_before_and_after_every_change():
    first, changes = base.utc_offsets("Europe/Berlin")
    checked = 0
    for starts, _ in changes:
        if not 2024 <= int(starts[:4]) <= 2032:
            continue
        at = datetime.strptime(starts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        for instant in (at - timedelta(seconds=1), at, at + timedelta(seconds=1)):
            assert in_database("Europe/Berlin", instant) == local_naive(instant), instant
            checked += 1
    assert checked == 3 * 18


@pytest.mark.django_db
def test_the_conversion_is_right_for_instants_drawn_over_fifty_years():
    rng = random.Random(20261126)
    start, span = datetime(2020, 1, 1, tzinfo=UTC), 50 * 365 * 86400
    for _ in range(250):
        instant = start + timedelta(seconds=rng.randrange(span))
        assert in_database("Europe/Berlin", instant) == local_naive(instant), instant


@pytest.mark.django_db
def test_other_zones_fixed_offsets_and_utc_work_too():
    instant = datetime(2026, 7, 1, 12, 0, 0, tzinfo=UTC)
    assert in_database("America/New_York", instant) == local_naive(instant, ZoneInfo("America/New_York"))
    assert in_database("Asia/Kolkata", instant) == datetime(2026, 7, 1, 17, 30)
    assert in_database("Asia/Tokyo", instant) == datetime(2026, 7, 1, 21, 0)  # never changes
    assert in_database("UTC+01:00", instant) == datetime(2026, 7, 1, 13, 0)
    assert in_database("UTC-02:30", instant) == datetime(2026, 7, 1, 9, 30)
    assert connection.ops._convert_sql_to_tz("x", [], "UTC") == ("x", [])


@pytest.mark.django_db
def test_parameters_are_repeated_with_each_copy_of_the_expression():
    sql, params = connection.ops._convert_sql_to_tz(
        "DATE_ADD(%s, INTERVAL %s DAY)", ["2026-03-28 22:30:00", 1], "Europe/Berlin"
    )
    assert sql.count("%s") == len(params) and params[:2] == ("2026-03-28 22:30:00", 1)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {sql}", params)
        # 28 March 22:30 UTC + 1 day = 29 March 22:30 UTC = 00:30 on 30 March in Berlin (summer time from 29 March)
        assert str(cursor.fetchone()[0]) == "2026-03-30 00:30:00"


@pytest.mark.django_db
def test_dates_months_and_hours_of_a_time_are_those_of_berlin():
    """What the lists and the monthly close ask for: `__date`, `__month`, `__hour`, TruncDate, TruncMonth."""
    # 22:59:59 UTC on 31 March is 00:59:59 on 1 April in Berlin (summer time); one second earlier it is still March
    late, early = datetime(2026, 3, 31, 22, 0, 0, tzinfo=UTC), datetime(2026, 3, 31, 21, 59, 59, tzinfo=UTC)
    new_year = datetime(2026, 12, 31, 23, 0, 0, tzinfo=UTC)  # 1 January 2027, 00:00 in Berlin (winter time)
    a, b, c = (Job.objects.create(kind="t", dedupe_key=str(i)) for i in range(3))
    for job, when in ((a, late), (b, early), (c, new_year)):
        Job.objects.filter(pk=job.pk).update(created_at=when)
    assert list(Job.objects.filter(created_at__date=date(2026, 4, 1)).values_list("pk", flat=True)) == [a.pk]
    assert list(Job.objects.filter(created_at__year=2027).values_list("pk", flat=True)) == [c.pk]
    assert sorted(Job.objects.filter(created_at__year=2026, created_at__month=3).values_list("pk", flat=True)) == [b.pk]
    assert Job.objects.get(pk=a.pk, created_at__hour=0)
    assert Job.objects.get(pk=c.pk, created_at__hour=0)
    days = dict(Job.objects.annotate(d=TruncDate("created_at")).values_list("pk", "d"))
    assert days == {a.pk: date(2026, 4, 1), b.pk: date(2026, 3, 31), c.pk: date(2027, 1, 1)}
    months = dict(Job.objects.annotate(m=TruncMonth("created_at")).values_list("pk", "m"))
    assert months[a.pk] == datetime(2026, 4, 1, tzinfo=BERLIN) and months[b.pk] == datetime(2026, 3, 1, tzinfo=BERLIN)
    assert months[c.pk] == datetime(2027, 1, 1, tzinfo=BERLIN)
