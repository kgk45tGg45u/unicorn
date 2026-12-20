from django.apps import AppConfig


class TestworldConfig(AppConfig):
    """The test world of fake people (staging only, owner's decision of 2026-12-20)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.testworld"
    label = "testworld"
