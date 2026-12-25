from django.apps import AppConfig


class MarketConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.market"
    label = "market"

    def ready(self):
        from apps.core.management.commands import daily

        from . import agreed, hourly, jobs, measure, needs, services, supplies, to_enter, waiting  # noqa: F401

        measure.register()
        needs.register()
        supplies.register()
        waiting.register()
        to_enter.register()
        agreed.register()

        for entry in (
            ("market.write_offs", {}),
            ("market.auto_confirm", {}),
            ("market.auto_confirm_bookings", {}),
            ("market.auto_confirm_jobs", {}),
            ("market.standing_orders", {}),
            ("market.expire_sales", {}),
            ("market.supplies", {}),
            ("market.plausibility", {}),
            ("market.demand_signals", {}),
        ):
            if entry not in daily.DAILY_JOBS:
                daily.DAILY_JOBS.append(entry)
