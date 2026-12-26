"""What a helper did for somebody, in everyday words, made from the recorded actions (P13.T10, P15.T35)."""

from django.apps import apps
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.core import words

# the recorded action -> what was done
DEEDS = {
    "order.placed": gettext_lazy("Something was ordered"),
    "order.cancelled": gettext_lazy("An order was taken back"),
    "standing_order.created": gettext_lazy("An order that comes again and again was started"),
    "waiting_list.joined": gettext_lazy("A place on the waiting list was taken"),
    "booking.made": gettext_lazy("A date was booked"),
    "job.asked": gettext_lazy("Somebody was asked for help"),
    "hold.placed": gettext_lazy("UNIQ were set aside"),
    "hours.submitted": gettext_lazy("Hours were entered"),
    "slot.performed": gettext_lazy("It was written down that a date took place"),
    "booking.no_show": gettext_lazy("It was written down that somebody did not come"),
    "job.done": gettext_lazy("It was written down that the work is done"),
    "job.no_show": gettext_lazy("It was written down that nobody was there"),
    "input.delivered": gettext_lazy("It was written down that something was delivered"),
    "ticket.created": gettext_lazy("A question, an idea or a complaint was written"),
    "ticket.comment": gettext_lazy("An answer or a comment was written"),
}


def _times(o):
    return f"{words.plain(o.quantity)} × {o.offer.item.name}"


# what the action was about -> (the model, what to read with it, how to name it)
ABOUT = {
    "OrderLine": ("market.OrderLine", ("offer__item",), _times),
    "StandingOrder": ("market.StandingOrder", ("offer__item",), _times),
    "WaitingListEntry": ("market.WaitingListEntry", ("item",), lambda o: o.item.name),
    "Booking": (
        "market.Booking",
        ("slot__offer__item",),
        lambda o: f"{o.slot.offer.item.name}, {words.at_time(o.slot.starts_at)}",
    ),
    "ServiceSlot": (
        "market.ServiceSlot",
        ("offer__item",),
        lambda o: f"{o.offer.item.name}, {words.at_time(o.starts_at)}",
    ),
    "Job": ("market.Job", ("offer__item",), lambda o: o.offer.item.name),
    "HoursEntry": (
        "units.HoursEntry",
        ("unit",),
        lambda o: f"{words.hm(o.minutes)}, {o.unit.name}, {words.on_day(o.date)}",
    ),
    "Hold": ("ledger.Hold", (), lambda o: f"{words.uniq(o.amount)} UNIQ"),
    "Ticket": ("tickets.Ticket", (), lambda o: o.title),
    "Comment": ("tickets.Comment", ("ticket",), lambda o: o.ticket.title),
}


def _names(events) -> dict:
    """(type, id) -> the name of the thing, read with one question to the database for each type."""
    wanted, names = {}, {}
    for e in events:
        if e.object_type in ABOUT and e.object_id:
            wanted.setdefault(e.object_type, set()).add(e.object_id)
    for kind, ids in wanted.items():
        model, related, name_of = ABOUT[kind]
        rows = apps.get_model(model).objects.select_related(*related).in_bulk(list(ids))
        names.update({(kind, str(pk)): name_of(row) for pk, row in rows.items()})
    return names


def told(events) -> list[dict]:
    """The recorded actions in words: when it was, who did it and what was done, newest first or as they come."""
    from .models import Member

    events = list(events)
    names = _names(events)
    helpers = dict(Member.objects.filter(number__in={e.acted_by for e in events}).values_list("number", "display_name"))
    rows = []
    for e in events:
        # Nothing that was done is left out, even when there are no words for it yet.
        what = str(DEEDS.get(e.verb) or _("Something else was done (%(what)s)") % {"what": e.verb})
        about = names.get((e.object_type, e.object_id))
        rows.append(
            {
                "when": e.created_at,
                "who": helpers.get(e.acted_by, e.acted_by),
                "number": e.acted_by,
                "what": f"{what}: {about}" if about else what,
            }
        )
    return rows
