"""The market's work that waits for its hours (P15.T34): jobs, sessions, batches and work for other units."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Prefetch
from django.urls import reverse
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _

from apps.catalogue import words as amounts
from apps.core import waiting
from apps.core.templatetags.ui_tags import day, daytime, hm
from apps.units import to_enter
from apps.units.models import HoursEntry
from apps.units.to_enter import ToEnter

from .models import Booking, InputRequest, Job, ProductionOrder, ServiceSlot
from .templatetags.market_tags import qty

AFTERWARDS = timedelta(days=14)  # so long a finished batch still asks for its hours


def _action(unit, name):
    return reverse("market:enter_work", args=[unit.slug, name])


def _job_action(job, name):
    return reverse("market:enter_job", args=[job.pk, name])


def jobs(member, units, mine):
    rows = Job.objects.filter(offer__unit__in=units, status="booked", starts_at__lte=timezone.now())
    if mine:
        rows = rows.filter(provider=member)
    for job in rows.select_related("offer__item", "customer", "provider"):
        who = job.customer.display_name
        line = _("%(when)s. Agreed: %(long)s.") % {"when": capfirst(daytime(job.starts_at)), "long": hm(job.minutes)}
        if job.provider_id != member.pk and job.provider_id:
            line = f"{job.provider.display_name} · {line}"
        yield ToEnter(
            key=f"job-{job.pk}",
            title=_("%(what)s for %(who)s") % {"what": job.offer.item.name, "who": who},
            line=line,
            url=_job_action(job, "done"),
            when=job.starts_at,
            question=_("How long did it take?"),
            hint=_("Only the work itself. The way there and back is counted by itself.") if job.travel_minutes else "",
            minutes=job.minutes,
            button=_("Send"),
            others=[(_("%(who)s was not there") % {"who": who}, _job_action(job, "no_show"), {})],
        )


def sessions(member, units, mine):
    booked = Prefetch(
        "bookings", Booking.objects.filter(status="booked").select_related("customer"), to_attr="who_booked"
    )
    rows = ServiceSlot.objects.filter(
        offer__unit__in=units, status__in=("open", "full"), starts_at__lte=timezone.now(), bookings__status="booked"
    )
    if mine:
        rows = rows.filter(provider=member)
    for slot in rows.distinct().select_related("offer__item", "offer__unit").prefetch_related(booked):
        offer = slot.offer
        long = offer.duration_minutes + (offer.travel_minutes if offer.place == "customer" else 0)
        names = ", ".join(b.customer.display_name for b in slot.who_booked)
        yield ToEnter(
            key=f"slot-{slot.pk}",
            title=offer.item.name,
            line=f"{capfirst(daytime(slot.starts_at))} · {names}",
            url=_action(offer.unit, "performed"),
            when=slot.starts_at,
            send={"id": slot.pk},
            hint=_("It counts as %(long)s for you, as planned.") % {"long": hm(long)},
            button=_("Yes, it took place"),
            others=[
                (
                    _("%(who)s did not come") % {"who": b.customer.display_name},
                    _action(offer.unit, "no_show"),
                    {"id": b.pk},
                )
                for b in slot.who_booked
            ],
        )


def _hours_of(orders) -> dict:
    """The minutes written down for each batch, by member: {batch: {member: minutes}}."""
    found: dict = {}
    rows = HoursEntry.objects.filter(ref_type="production_order", ref_id__in=[str(po.pk) for po in orders])
    for ref, member, minutes in rows.exclude(status="rejected").values_list("ref_id", "member_id", "minutes"):
        by_member = found.setdefault(int(ref), {})
        by_member[member] = by_member.get(member, 0) + minutes
    return found


def _finished(units) -> list:
    orders = ProductionOrder.objects.filter(offer__unit__in=units, status="done")
    orders = orders.filter(done_at__gte=timezone.now() - AFTERWARDS)
    return list(orders.select_related("offer__item", "offer__unit").order_by("done_at"))


def without_hours(units) -> list:
    """The batches that were finished in the last days, but nobody wrote down any hours for them."""
    finished = _finished(units)
    entered = _hours_of(finished)
    return [po for po in finished if po.pk not in entered]


def batches(member, units, mine):
    from .waiting import _start_by

    today = timezone.localdate()
    running = ProductionOrder.objects.filter(offer__unit__in=units, status__in=("open", "started"))
    running, finished = list(running.select_related("offer__item", "offer__unit")), _finished(units)
    entered = _hours_of([*running, *finished])
    for po in [*running, *finished]:
        hours = entered.get(po.pk, {})
        if po.status == "done":
            if member.pk in hours:
                continue  # finished, and their hours are written down
            line = _("Finished: %(day)s") % {"day": day(po.done_at)}
        else:
            line = _("To be ready: %(day)s") % {"day": day(po.due_date)}
        if member.pk in hours:
            line += " · " + _("You entered %(long)s so far") % {"long": hm(hours[member.pk])}
        yield ToEnter(
            key=f"batch-{po.pk}",
            title=f"{qty(po.quantity_done if po.status == 'done' else po.quantity)} × {po.offer.item.name}",
            line=line,
            url=_action(po.offer.unit, "hours"),
            when=waiting.start_of(po.due_date),
            send={"id": po.pk},
            question=_("How long did you work on it?"),
            day=min(today, timezone.localtime(po.done_at).date() if po.done_at else today).isoformat(),
            made="" if po.status == "done" else qty(po.quantity),
            button=_("Send"),
            # not begun yet, or finished by the colleagues who wrote down theirs
            later=(po.status == "open" and _start_by(po) > today) or (po.status == "done" and bool(hours)),
        )


def for_other_units(member, units, mine):
    owners = ("production_order__offer__unit", "job__offer__unit", "slot__offer__unit", "supply__offer__unit")
    rows = InputRequest.objects.filter(
        supplier_offer__unit__in=units,
        source="unicorn",
        status__in=("open", "confirmed"),
        child_production_order__isnull=True,
    )
    for r in rows.select_related("item__uom", "supplier_offer__unit", *owners):
        by_hour = r.item.uom_id == "h"
        asked = hm(int(r.quantity * 60)) if by_hour else amounts.amount(r.quantity, r.item.uom)
        yield ToEnter(
            key=f"need-{r.pk}",
            title=_("%(what)s for %(who)s") % {"what": r.item.name, "who": r.consumer_unit.name},
            line=_("Until %(day)s. Asked for: %(long)s.") % {"day": day(r.due_date), "long": asked},
            url=_action(r.supplier_offer.unit, "deliver_service_input"),
            when=waiting.start_of(r.due_date),
            send={"id": r.pk},
            question=_("How long did it take?"),
            hint=_("Enter it when the work is done."),
            minutes=int(r.quantity * Decimal(60)) if by_hour else None,
            button=_("It is done"),
        )


def register():
    for source in (jobs, sessions, batches, for_other_units):
        to_enter.register(source)
