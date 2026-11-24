from django.core.management.base import BaseCommand

from apps.core.tick import run_tick


class Command(BaseCommand):
    help = "Do what is due now: the daily work (once a day) and the queued jobs. This is the one cron job."

    def add_arguments(self, parser):
        parser.add_argument("--max-seconds", type=int, default=900)

    def handle(self, *args, **options):
        done = run_tick(max_seconds=options["max_seconds"])
        daily = "daily work done, " if done["daily"] else ""
        self.stdout.write(f"{daily}{done['jobs']} job(s) run.")
