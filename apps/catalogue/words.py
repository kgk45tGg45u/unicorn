"""Small phrases about needed things, the same on every page (P15.T29)."""

from decimal import Decimal

from django.utils.translation import gettext as _
from django.utils.translation import ngettext


def plain(n) -> str:
    """A number without trailing zeros: 20.00 becomes 20 and 2.50 becomes 2.5."""
    return format(Decimal(str(n or 0)).normalize(), "f")


def work(n, counted_in) -> str:
    """An amount of work: "1 job", "20 jobs", "2.5 hours of work", "8 sessions", "5 times"."""
    k = 1 if n is not None and Decimal(str(n)) == 1 else 2
    text = {
        "job": ngettext("%(n)s job", "%(n)s jobs", k),
        "hour": ngettext("%(n)s hour of work", "%(n)s hours of work", k),
        "session": ngettext("%(n)s session", "%(n)s sessions", k),
        "batch": ngettext("%(n)s time", "%(n)s times", k),
    }.get(counted_in, "%(n)s")
    return text % {"n": plain(n)}


def how_often(row) -> str:
    """How often a needed thing is needed: "once per job", "one lasts for about 20 jobs", "once a month"."""
    if row.rhythm == "lasting":
        return _("lasts for about %(work)s") % {"work": work(row.lasts_for, row.counted_in)}
    if row.rhythm == "month":
        return _("once a month, for about %(work)s") % {"work": work(row.lasts_for, row.counted_in)}
    if row.rhythm == "year":
        return _("once a year, for about %(work)s") % {"work": work(row.lasts_for, row.counted_in)}
    return {
        "job": _("once per job"),
        "hour": _("for each hour"),
        "session": _("for each session"),
        "batch": _("for each batch"),
    }[row.counted_in]
