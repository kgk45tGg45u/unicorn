from django.apps import AppConfig


class OperatorsConfig(AppConfig):
    """The operators' pages: every fund's balance (everywhere) and, on staging only, the operator's switches."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.operators"
    label = "operators"

    def ready(self):
        from django.contrib import admin

        from apps.members import services as member_services

        from . import services

        if services.verification_waiver not in member_services.VERIFICATION_WAIVERS:
            member_services.VERIFICATION_WAIVERS.append(services.verification_waiver)
        admin.site.index_template = "operators/admin_index.html"  # the admin's front page links to our pages
