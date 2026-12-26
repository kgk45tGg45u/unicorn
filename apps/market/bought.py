"""“What I ordered and booked”: things, dates and jobs in one list, each with a sentence that says how it stands (T35).

What waits for the customer's answer comes first, then what is still to come, then what is over.
"""

from dataclasses import dataclass, field
from datetime import datetime

from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.core import waiting
from apps.core.words import day, daytime, hm, uniq

from . import hourly, services
from .models import Booking, Job, OrderLine, StandingOrder
from .templatetags.market_tags import qty

ANSWER, OPEN, PAST = "answer", "open", "past"
MOST = 100


@dataclass
class Bought:
    kind: str  # line, booking or job
    thing: object
    title: str
    offer: object
    state: str  # how it stands, in a sentence
    group: str
    when: datetime  # what is nearest comes first
    cost: str = ""
    actions: set = field(default_factory=set)

    @property
    def key(self):
        return f"{self.kind}-{self.thing.pk}"

    @property
    def helper(self):
        """Who did this for them (P13.T10)."""
        return self.thing.order.acted_by if self.kind == "line" else self.thing.acted_by

    @property
    def in_dispute(self) -> bool:
        if self.kind == "line":
            return bool(self.thing.disputed_at) and self.group != PAST
        return self.thing.status == "disputed"


REPORTED = gettext_lazy("You reported a problem. Some members chosen at random look at it.")


def _cost(amount, free, set_aside) -> str:
    if free:
        return _("free")
    if amount is None:
        return ""
    words = {"n": uniq(amount)}
    return _("%(n)s UNIQ, set aside for it") % words if set_aside else _("%(n)s UNIQ") % words


def _line(line) -> Bought:
    words = {"unit": line.offer.unit.name, "town": line.offer.unit.town, "day": day(line.due_date)}
    ship = getattr(line, "shipment", None)
    group, set_aside = OPEN, True
    if line.status == OrderLine.DELIVERED:
        group, set_aside = PAST, False
        state = _("You got it: %(day)s.") % {"day": day(line.delivered_at)}
    elif line.status == OrderLine.REFUSED:
        group, set_aside = PAST, False
        state = _("You did not want it any more. The UNIQ are used, because it was made for you already.")
    elif line.status == OrderLine.CANCELLED:
        group, set_aside = PAST, False
        state = _("Cancelled. You have your UNIQ back.")
    elif line.disputed_at:
        state = REPORTED
    elif line.status == OrderLine.HANDED_OVER:
        group, state = ANSWER, _("Do you have it? If you do not answer, it counts as yes after a while.")
    elif line.status in (OrderLine.READY, OrderLine.FROM_STOCK):
        state = _ready(ship, words)
        group = ANSWER if ship is None or ship.mode in ("pickup", "pickup_point") else OPEN
    elif line.production_order_id and line.production_order.status == "started":
        state = _("It is being made now, and ready about %(day)s.") % words
    else:
        state = _("It will be made for you, and is ready about %(day)s.") % words if line.due_date else _("Ordered.")
    cost = "" if line.status == OrderLine.CANCELLED else _cost(line.total_uniq, False, set_aside)
    when = waiting.start_of(line.due_date) if line.due_date else line.created_at
    title = f"{qty(line.quantity)} × {line.offer.item.name}"
    return Bought("line", line, title, line.offer, state, group, when, cost, services.line_actions(line))


def _ready(ship, words) -> str:
    if ship is None or ship.mode == "pickup":
        if words["town"]:
            return _("It is ready. You can collect it at %(unit)s in %(town)s.") % words
        return _("It is ready. You can collect it at %(unit)s.") % words
    if ship.mode == "pickup_point":
        point = ship.pickup_point.name if ship.pickup_point_id else words["unit"]
        return _("It is ready. You can collect it at %(point)s.") % {"point": point}
    if ship.status == "sent":
        text = _("It is on its way to you.")
        return f"{text} {_('Number of the parcel: %(n)s') % {'n': ship.tracking}}" if ship.tracking else text
    if ship.status == "failed":
        return _("It did not arrive well. %(unit)s looks for a way to put it right.") % words
    return _("It is ready and will be sent to you.")


def _booking(b) -> Bought:
    slot, offer = b.slot, b.slot.offer
    words = {"when": daytime(slot.starts_at), "who": slot.provider.display_name, "day": day(slot.starts_at)}
    group = OPEN
    if b.status == "booked":
        if slot.starts_at > timezone.now():
            state = capfirst(_("%(when)s. Your place is booked.") % words)
        else:
            state = capfirst(_("%(when)s. When it is over, %(who)s says so, and then you are asked.") % words)
    elif b.status == "performed":
        group, state = ANSWER, capfirst(_("%(when)s. Did it take place?") % words)
    elif b.status == "disputed":
        state = REPORTED
    else:
        group = PAST
        state = {
            "confirmed": _("It took place: %(day)s."),
            "no_show": _("%(who)s says that you were not there: %(day)s."),
            "cancelled": _("Cancelled. You have your UNIQ back."),
        }[b.status] % words
    cost = "" if b.status in ("cancelled", "no_show") else _cost(b.price_uniq, b.hold_id is None, group != PAST)
    return Bought("booking", b, offer.item.name, offer, state, group, slot.starts_at, cost, services.booking_actions(b))


def _job(job) -> Bought:
    offer = job.offer
    who = job.provider.display_name if job.provider_id else offer.unit.name
    words = {"who": who, "long": hm(job.minutes), "when": daytime(job.starts_at)}
    group = OPEN
    if job.status == "asked":
        wish = " ".join(w for w in (day(job.wished_date), str(job.get_wished_time_display() or "")) if w)
        state = _("You asked for %(long)s. %(who)s has not answered yet.") % words
        if job.wished_date or job.wished_time:
            state = _("You asked for %(long)s (%(wish)s). %(who)s has not answered yet.") % {**words, "wish": wish}
    elif job.status == "proposed":
        group = ANSWER
        words.update(when=daytime(job.proposed_starts_at), long=hm(job.proposed_minutes or job.minutes))
        state = _("%(who)s proposes: %(when)s, for %(long)s.") % words
        if job.proposal_note:
            state += f" “{job.proposal_note}”"
    elif job.status == "booked":
        state = _("Agreed: %(when)s, for %(long)s, with %(who)s.") % words
    elif job.status == "done":
        group, words["real"] = ANSWER, hm(job.real_minutes)
        state = _("%(who)s worked %(real)s. Is everything right?") % words
        if job.extra_minutes:
            state = _("%(who)s worked %(real)s. You had agreed on %(long)s.") % words
    elif job.status == "disputed":
        state = REPORTED
    else:
        group = PAST
        words.update(day=day(job.starts_at), long=hm(job.paid_minutes or job.minutes))
        state = {
            "confirmed": _("Done: %(day)s, %(long)s, by %(who)s."),
            "declined": _("%(who)s could not do it. You have your UNIQ back."),
            "cancelled": _("Cancelled. You have your UNIQ back."),
            "no_show": _("%(who)s says that nobody was there: %(day)s. You have your UNIQ back."),
        }[job.status] % words
    paid = job.charged_uniq if job.charged_uniq is not None else job.price_uniq
    cost = _cost(paid, job.free, group != PAST) if group != PAST or job.status == "confirmed" else ""
    when = job.starts_at or job.proposed_starts_at or job.created_at
    return Bought("job", job, offer.item.name, offer, state, group, when, cost, hourly.customer_actions(job))


def all_of(member) -> dict:
    """Everything the member ordered or booked, by group: the nearest first, and of what is over the last one first."""
    lines = OrderLine.objects.filter(order__buyer=member).select_related(
        "offer__item", "offer__unit", "production_order", "order__acted_by", "shipment__pickup_point"
    )
    bookings = Booking.objects.filter(customer=member).select_related(
        "slot__offer__item", "slot__offer__unit", "slot__provider", "acted_by"
    )
    jobs = Job.objects.filter(customer=member).select_related("offer__item", "offer__unit", "provider", "acted_by")
    rows = [
        *map(_line, lines.order_by("-created_at", "-id")[:MOST]),
        *map(_booking, bookings.order_by("-created_at", "-id")[:MOST]),
        *map(_job, jobs.order_by("-created_at", "-id")[:MOST]),
    ]
    rows.sort(key=lambda r: r.when)
    found = {group: [r for r in rows if r.group == group] for group in (ANSWER, OPEN, PAST)}
    found[PAST].reverse()
    found["again"] = StandingOrder.objects.filter(member=member).exclude(status="ended").select_related("offer__item")
    return found
