from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.core import health
from apps.core.jobs import enqueue, run_due

# Later phases add their daily jobs here, as (kind, payload) pairs.
DAILY_JOBS: list[tuple[str, dict]] = []


def run_daily(max_seconds=55) -> int:
    """Queue the daily jobs (once per day, by dedupe_key), run what is due, leave the mark for /healthz."""
    today = timezone.localdate().isoformat()
    for kind, payload in DAILY_JOBS:
        enqueue(kind, payload, dedupe_key=f"daily:{kind}:{today}")
    ran = run_due(max_seconds=max_seconds)
    health.note_daily_run()  # /healthz looks at this
    return ran


class Command(BaseCommand):
    help = "Queue the daily jobs and run them."

    def handle(self, *args, **options):
        self.stdout.write(f"{run_daily()} job(s) run.")
