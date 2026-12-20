from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import StagingState


@admin.register(StagingState)
class StagingStateAdmin(ReadOnlyAdmin):
    list_display = ("__str__", "changed_at")
