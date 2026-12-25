from django.apps import AppConfig


class CatalogueConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.catalogue"
    label = "catalogue"

    def ready(self):
        from apps.core.management.commands import daily

        from . import jobs, offering, services, waiting  # noqa: F401

        waiting.register()
        offering.register()

        for entry in (
            ("catalogue.ask_own_free", {}),
            ("catalogue.join_forces", {}),
            ("catalogue.retire_placeholders", {}),
        ):
            if entry not in daily.DAILY_JOBS:
                daily.DAILY_JOBS.append(entry)
