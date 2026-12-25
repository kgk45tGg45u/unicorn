"""Small phrases about needed things, the same on every page (P15.T29)."""

from decimal import Decimal

from django.utils.translation import gettext as _
from django.utils.translation import ngettext


def plain(n) -> str:
    """A number without trailing zeros: 20.00 becomes 20 and 2.50 becomes 2.5."""
    return format(Decimal(str(n or 0)).normalize(), "f")


def euros(n) -> str:
    """Money in words: "30 euros", "0.50 euros"."""
    n = Decimal(str(n or 0)).quantize(Decimal("0.01"))
    return ngettext("%(n)s euro", "%(n)s euros", 1 if n == 1 else 2) % {"n": plain(n) if n == int(n) else n}


def amount(n, uom) -> str:
    """An amount with its measure: "1 piece", "20 pieces", "0.5 litres"."""
    k = 1 if n is not None and Decimal(str(n)) == 1 else 2
    text = {
        "pc": ngettext("%(n)s piece", "%(n)s pieces", k),
        "kg": ngettext("%(n)s kilogram", "%(n)s kilograms", k),
        "g": ngettext("%(n)s gram", "%(n)s grams", k),
        "l": ngettext("%(n)s litre", "%(n)s litres", k),
        "ml": ngettext("%(n)s millilitre", "%(n)s millilitres", k),
        "m": ngettext("%(n)s metre", "%(n)s metres", k),
        "m2": ngettext("%(n)s square metre", "%(n)s square metres", k),
        "m3": ngettext("%(n)s cubic metre", "%(n)s cubic metres", k),
        "km": ngettext("%(n)s kilometre", "%(n)s kilometres", k),
        "kwh": ngettext("%(n)s kilowatt hour", "%(n)s kilowatt hours", k),
        "h": ngettext("%(n)s hour", "%(n)s hours", k),
        "service": ngettext("%(n)s time", "%(n)s times", k),
    }.get(uom.code, f"%(n)s {uom.name}")
    return text % {"n": plain(n)}


def measure(uom) -> str:
    """The word after a field for a number: "pieces", "kilograms"."""
    return amount(2, uom).partition(" ")[2]


def needed(row) -> str:
    """How much of a thing is needed, and when: "2 for each job", "0.5 litres for each hour", "one lasts for about 40
    jobs", "1 a month, for about 20 jobs". Pieces need no word."""
    pieces = row.item.uom_id == "pc"
    n = plain(row.quantity_per_batch) if pieces else amount(row.quantity_per_batch, row.item.uom)
    if row.rhythm:
        words = {"n": n, "work": work(row.lasts_for, row.counted_in)}
        if row.rhythm == "lasting":
            if n == "1":
                return _("one lasts for about %(work)s") % words
            return _("%(n)s last for about %(work)s") % words
        text = (
            _("%(n)s a month, for about %(work)s") if row.rhythm == "month" else _("%(n)s a year, for about %(work)s")
        )
        return text % words
    return {
        "job": _("%(n)s for each job"),
        "hour": _("%(n)s for each hour"),
        "session": _("%(n)s each time"),
        "batch": _("%(n)s for each go"),
    }[row.counted_in] % {"n": n}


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
