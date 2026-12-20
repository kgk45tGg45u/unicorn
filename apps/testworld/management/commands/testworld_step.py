from django.core.management.base import BaseCommand, CommandError

from apps.testworld import engine


class Command(BaseCommand):
    help = "Staging only: run steps of the test world (each about 12 hours of life), like the button does."

    def add_arguments(self, parser):
        parser.add_argument("--steps", type=int, default=1)

    def handle(self, *args, **options):
        for _i in range(max(1, options["steps"])):
            try:
                step = engine.run_step(started_by="command")
            except engine.WorldError as e:
                raise CommandError(str(e)) from None
            self.stdout.write(
                f"Step {step.number}: {step.total('ok')} done, {step.total('refused')} refused by the app, "
                f"{step.total('error')} errors{' (cut short)' if step.cut_short else ''}."
            )
