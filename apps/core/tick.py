"""The one thing cron calls (`manage.py tick`, every 20 minutes or so): whatever is due, is done.

Cron is only a heartbeat. The code itself knows what is due:
- the daily work, once per Berlin day, on the first tick after 00:05 (it includes closing last month, see
  `macro.close_period`, which is safe to run twice);
- the queued background jobs, whose `run_after` has passed.
A late tick only makes things late, never wrong or doubled: jobs are safe to run twice, and the daily work is
remembered in `SiteState.last_daily_at`.
"""

from datetime import time

from django.utils import timezone

from . import health
from .jobs import run_due

DAILY_AT = time(0, 5)  # Berlin time


def daily_is_due(now=None) -> bool:
    from apps.members.models import SiteState

    local = timezone.localtime(now or timezone.now())
    if local.time() < DAILY_AT:
        return False
    last = SiteState.get().last_daily_at
    return last is None or timezone.localtime(last).date() < local.date()


def run_tick(max_seconds=900, now=None) -> dict:
    """Do what is due. Returns {"daily": bool, "jobs": how many jobs ran}."""
    from .management.commands.daily import run_daily

    did_daily = daily_is_due(now)
    ran = run_daily(max_seconds=max_seconds) if did_daily else 0
    ran += run_due(max_seconds=max_seconds)
    health.note_jobs_run()  # /healthz looks at this
    return {"daily": did_daily, "jobs": ran}
