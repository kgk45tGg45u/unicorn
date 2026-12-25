"""Fields that are easier to fill in than the usual ones (P15.T32)."""

from django import forms
from django.utils.dates import MONTHS
from django.utils.translation import gettext_lazy as _


class DayMonthYear(forms.Widget):
    """A day in three small fields: the day as a number, the month from a list, the year as a number.

    For a birthday this is easier than a calendar, which opens at today. A whole day ("1990-05-05") is taken too.
    """

    template_name = "core/day_month_year.html"
    is_group = True

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        parts = [*str(value.isoformat() if hasattr(value, "isoformat") else value or "").split("-"), "", "", ""][:3]
        year, month, day = (p.lstrip("0") for p in parts)
        context.update(
            {"name": name, "day": day, "month": month, "year": year, "months": [(str(n), m) for n, m in MONTHS.items()]}
        )
        return context

    def value_from_datadict(self, data, files, name):
        if name in data:
            return data.get(name)
        parts = [(data.get(f"{name}_{part}") or "").strip() for part in ("year", "month", "day")]
        return "-".join(parts) if any(parts) else ""

    def value_omitted_from_data(self, data, files, name):
        return not any(f"{name}{end}" in data for end in ("", "_day", "_month", "_year"))


class BirthdayField(forms.DateField):
    widget = DayMonthYear
    default_error_messages = {
        "required": _("Please enter the day, the month and the year."),
        "invalid": _("Please look at the day, the month and the year again. For example: 5 May 1990."),
    }

    def __init__(self, **kwargs):
        super().__init__(input_formats=["%Y-%m-%d"], **kwargs)
