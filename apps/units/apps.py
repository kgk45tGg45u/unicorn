from django.apps import AppConfig


class UnitsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.units"
    label = "units"

    def ready(self):
        from apps.core.management.commands import daily

        from . import jobs, services, waiting  # noqa: F401

        waiting.register()

        for entry in (
            ("units.close_decisions", {}),
            ("units.rotate", {}),
            ("units.end_trials", {}),
            ("units.dormant", {}),
            ("units.hand_hours_due", {}),
        ):
            if entry not in daily.DAILY_JOBS:
                daily.DAILY_JOBS.append(entry)
