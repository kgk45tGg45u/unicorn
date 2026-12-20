from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import Person, Step, World


@admin.register(World)
class WorldAdmin(ReadOnlyAdmin):
    list_display = ("__str__", "target_size", "started_at")


@admin.register(Person)
class PersonAdmin(ReadOnlyAdmin):
    list_display = ("number", "kind", "lazy", "offers", "trade", "stage", "mood", "member")
    list_filter = ("kind", "lazy", "stage", "mood")


@admin.register(Step)
class StepAdmin(ReadOnlyAdmin):
    list_display = ("number", "started_at", "finished_at", "started_by", "cut_short")
    exclude = ("log",)
