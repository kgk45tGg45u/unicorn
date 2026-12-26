"""Numbers, days and lengths of time as people say them, the same on pages, in messages and in emails (P15.T31, T35)."""

from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

NARROW = "\u00a0"  # a space that keeps a number and its word on one line


def plain(n) -> str:
    """A number without trailing zeros: 20.00 becomes 20 and 2.50 becomes 2.5."""
    return format(Decimal(str(n or 0)).normalize(), "f")


def decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)


def uniq(amount) -> str:
    """An amount without needless zeros: 3.2500 becomes 3.25, 2.0000 becomes 2, 0.1425 becomes 0.14."""
    value = decimal(amount)
    if abs(value) >= Decimal("0.01") or value == 0:
        value = value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return format(value.normalize(), "f") if value else "0"


def euros(amount) -> str:
    """ "30 euros", "0.50 euros", "1 euro"."""
    value = decimal(amount or 0).quantize(Decimal("0.01"), ROUND_HALF_UP)
    n = plain(value) if value == int(value) else value
    return ngettext("%(n)s euro", "%(n)s euros", 1 if value == 1 else 2) % {"n": n}


def money(amount, currency="EUR") -> str:
    """ "30 euros", or "30 CHF" for the money of another country."""
    if currency == "EUR":
        return euros(amount)
    value = decimal(amount or 0).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"{plain(value) if value == int(value) else value} {currency}"


# --- Lengths of time ---


def about_months(n) -> str:
    """How long something lasts: "about 15 months", "less than a month". Nobody plans with 15.38 months."""
    if n is None:
        return _("nobody can say that yet")
    whole = int(decimal(n).to_integral_value(ROUND_HALF_UP))
    if whole < 1:
        return _("less than a month")
    return ngettext("about %(n)s month", "about %(n)s months", whole) % {"n": whole}


def _parts(minutes):
    minutes = int(minutes or 0)
    return minutes // 60, minutes % 60


def hm(minutes) -> str:
    """150 becomes "2 h 30 min", with spaces that never break a line."""
    try:
        h, m = _parts(minutes)
    except (TypeError, ValueError):
        return minutes
    if h and m:
        text = _("%(h)s h %(m)s min") % {"h": h, "m": m}
    else:
        text = _("%(h)s h") % {"h": h} if h else _("%(m)s min") % {"m": m}
    return text.replace(" ", NARROW)


def long_hm(minutes) -> str:
    """150 becomes "2 hours 30 minutes"."""
    try:
        h, m = _parts(minutes)
    except (TypeError, ValueError):
        return minutes
    words = []
    if h or not m:
        words.append(ngettext("%(n)s hour", "%(n)s hours", h) % {"n": h})
    if m:
        words.append(ngettext("%(n)s minute", "%(n)s minutes", m) % {"n": m})
    return " ".join(words)


# --- Days ---


def _day_of(value) -> date:
    return timezone.localtime(value).date() if isinstance(value, datetime) else value


def on_day(value) -> str:
    """A day that is still right when somebody reads it later, for messages: "Fri 25 Dec", with the year when it is
    another one."""
    if not value:
        return ""
    when = _day_of(value)
    return date_format(when, "D j M" if when.year == timezone.localdate().year else "D j M Y")


def at_time(value) -> str:
    """ "Fri 25 Dec, 10:00", for messages."""
    return f"{on_day(value)}, {timezone.localtime(value):%H:%M}" if value else ""


def day(value) -> str:
    """A day as people say it: "today", "tomorrow", "Fri 25 Dec". For pages, which are read now."""
    if not value:
        return ""
    days = (_day_of(value) - timezone.localdate()) // timedelta(days=1)
    near = {0: _("today"), 1: _("tomorrow"), -1: _("yesterday")}
    return near.get(days) or on_day(value)


def daytime(value) -> str:
    """ "tomorrow, 10:00"."""
    return f"{day(value)}, {timezone.localtime(value):%H:%M}" if value else ""


def month(value) -> str:
    """ "December 2026"."""
    return date_format(_day_of(value), "F Y") if value else ""
