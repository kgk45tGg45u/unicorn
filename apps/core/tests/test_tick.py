"""`manage.py tick` is the one cron job: whatever is due gets done, and a late or repeated tick does no harm."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone
from freezegun import freeze_time

from apps.core import tick
from apps.core.jobs import enqueue
from apps.core.models import Job
from apps.members.models import SiteState

pytestmark = pytest.mark.django_db

# Berlin is UTC+1 in winter: 2027-03-01 00:10 in Berlin is 2027-02-28 23:10 UTC.


def test_the_daily_work_is_not_due_before_00_05_berlin_time():
    with freeze_time("2027-02-28 23:04:00"):  # 00:04 in Berlin
        assert tick.daily_is_due() is False
    with freeze_time("2027-02-28 23:05:00"):  # 00:05 in Berlin
        assert tick.daily_is_due() is True


def test_the_daily_work_runs_once_per_berlin_day_on_the_first_tick_after_00_05():
    with freeze_time("2027-02-28 23:10:00"):  # 00:10 on 1 March, Berlin
        assert tick.run_tick()["daily"] is True
    with freeze_time("2027-03-01 08:10:00"):  # the same day, a later tick
        assert tick.run_tick()["daily"] is False
    with freeze_time("2027-03-01 22:50:00"):  # 23:50 the same Berlin day
        assert tick.run_tick()["daily"] is False
    with freeze_time("2027-03-01 23:30:00"):  # 00:30 the next Berlin day: a late tick is fine
        assert tick.run_tick()["daily"] is True


def test_a_tick_runs_the_queued_jobs_that_are_due_and_not_the_ones_that_are_not():
    with freeze_time("2027-03-01 10:00:00"):
        due = enqueue("core.ping", {"x": 1})
        later = enqueue("core.ping", {"x": 2}, run_after=timezone.now() + timedelta(hours=1))
        done = tick.run_tick()
        assert done["jobs"] >= 1
        assert Job.objects.get(pk=due.pk).status == Job.DONE
        assert Job.objects.get(pk=later.pk).status == Job.QUEUED


def test_a_tick_leaves_its_marks_for_healthz():
    assert SiteState.get().last_jobs_run_at is None
    with freeze_time("2027-02-28 23:10:00"):
        tick.run_tick()
        state = SiteState.objects.get()
        assert state.last_jobs_run_at == timezone.now() and state.last_daily_at == timezone.now()


def test_the_command_says_what_it_did():
    out = StringIO()
    with freeze_time("2027-02-28 23:10:00"):
        call_command("tick", stdout=out)
    assert "daily work done" in out.getvalue() and "job(s) run" in out.getvalue()
    out = StringIO()
    with freeze_time("2027-03-01 08:10:00"):
        call_command("tick", stdout=out)
    assert "daily work done" not in out.getvalue()
