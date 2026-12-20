from django.db import models


class StagingState(models.Model):
    """Staging only: the operator's switches (owner's decision of 2026-12-20, docs/11). A single row.

    The row exists in production too, but nothing reads it there: every use first checks `settings.STAGING`."""

    verification_off = models.BooleanField(default=True)  # new members are verified when they sign the contract
    changed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return "staging: verification off" if self.verification_off else "staging: verification on"

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]
