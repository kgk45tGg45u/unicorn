"""Fields that are easier to fill in than the usual ones (P15.T32, T33)."""

from decimal import Decimal, InvalidOperation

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


class HoursMinutes(forms.Widget):
    """A length of time: hours as a number and minutes from a short list. "1,5" hours are understood too."""

    template_name = "core/hours_minutes.html"
    is_group = True

    def __init__(self, step=5, attrs=None):
        super().__init__(attrs)
        self.step = step

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        try:
            hours, minutes = divmod(int(value), 60)
        except (TypeError, ValueError):  # nothing yet, or something that is not a number
            hours, minutes = ("", 0) if value in (None, "") else (value, 0)
        steps = list(range(0, 60, self.step))
        if minutes not in steps:
            steps = sorted([*steps, minutes])
        key = (attrs or {}).get("id") or f"id_{name}"
        context.update({"name": name, "key": key, "hours": hours, "minutes": minutes, "steps": steps})
        return context

    def value_from_datadict(self, data, files, name):
        if name in data:
            return data.get(name)
        hours, minutes = ((data.get(f"{name}_{part}") or "").strip() for part in ("h", "m"))
        if hours in ("", "0") and minutes in ("", "0"):
            return "0" if hours == "0" else ""
        try:
            return str(int(Decimal(hours.replace(",", ".") or 0) * 60) + int(minutes or 0))
        except (InvalidOperation, ValueError, OverflowError):
            return hours  # the field says that this is not a number

    def value_omitted_from_data(self, data, files, name):
        return not any(f"{name}{end}" in data for end in ("", "_h", "_m"))


class DurationField(forms.IntegerField):
    """A length of time, kept in whole minutes."""

    default_error_messages = {
        "required": _("Please say how long, in hours and minutes."),
        "invalid": _("Please write the hours as a number, for example 1 or 1.5."),
    }

    def __init__(self, *, step=5, least=1, most=24 * 60, **kwargs):
        self.least, self.most = least, most
        super().__init__(widget=HoursMinutes(step=step), **kwargs)

    def validate(self, value):
        super().validate(value)
        if value is None:
            return
        if value < self.least:
            raise forms.ValidationError(_("Please say how long, in hours and minutes."))
        if value > self.most:
            raise forms.ValidationError(_("That is too long. Please look at the hours again."))


def read_duration(data, name="time", least=1, most=24 * 60):
    """The minutes that were typed into `HoursMinutes` fields, or None if nothing was. Raises ValidationError."""
    field = DurationField(least=least, most=most, required=False)
    return field.clean(field.widget.value_from_datadict(data, {}, name))
