"""What waits for a member in the market: as a customer, and where they work (P15.T31)."""

from datetime import timedelta

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.waiting import BUY, WORK, Coming, Waiting
from apps.core.words import day, daytime, hm
from apps.units import services as unit_services

from . import to_enter
from .models import Booking, InputRequest, Job, OrderLine, ProductionOrder, ServiceSlot
from .templatetags.market_tags import qty

START_AHEAD = timedelta(days=7)  # a batch is shown a week before it has to be started


def _who(job):
    """The person who does the job, or the unit while nobody took it."""
    return job.provider.display_name if job.provider_id else job.offer.unit.name


def _things(line) -> str:
    """ "2 × Bread"."""
    return f"{qty(line.quantity)} × {line.offer.item.name}"


def for_customer(member):
    orders = reverse("market:my_orders")
    jobs = Job.objects.filter(customer=member, status__in=("proposed", "done"))
    for job in jobs.select_related("offer__item", "offer__unit", "provider"):
        words = {"who": _who(job), "what": job.offer.item.name}
        if job.status == "proposed":
            when = {"when": daytime(job.proposed_starts_at), "long": hm(job.proposed_minutes or job.minutes)}
            title = _("%(who)s proposes another time for %(what)s") % words
            line = _("%(when)s, %(long)s. Say yes or no.") % when
        else:
            title = _("%(what)s is done. Is everything right?") % words
            line = _("%(who)s worked %(long)s. Say yes, or report a problem.") % {
                **words,
                "long": hm(job.real_minutes or job.minutes),
            }
        icon = "calendar" if job.status == "proposed" else "check"
        yield Waiting(title, f"{orders}#job-{job.pk}", line, BUY, icon, do=_("Answer"))
    bookings = Booking.objects.filter(customer=member, status="performed").select_related("slot__offer__item")
    for b in bookings:
        yield Waiting(
            _("Did %(what)s take place?") % {"what": b.slot.offer.item.name},
            f"{orders}#booking-{b.pk}",
            _("%(when)s. Say yes, or report a problem.") % {"when": capfirst(daytime(b.slot.starts_at))},
            BUY,
            "check",
            do=_("Answer"),
        )
    lines = OrderLine.objects.filter(order__buyer=member, status__in=("ready", "from_stock", "handed_over"))
    for line in lines.select_related("offer__item", "offer__unit", "shipment__pickup_point"):
        ship = getattr(line, "shipment", None)
        if line.status == "handed_over":
            title = _("Did you get %(things)s?") % {"things": _things(line)}
            text = _("Say yes, or report a problem.")
        elif ship is None or ship.mode == "pickup":
            title = _("%(things)s: ready for you") % {"things": _things(line)}
            text = _("You can collect it at %(unit)s.") % {"unit": line.offer.unit.name}
        else:
            continue  # on its way
        word = _("Answer") if line.status == "handed_over" else _("Look at it")
        yield Waiting(title, f"{orders}#line-{line.pk}", text, BUY, "box", do=word)


def messages(member):
    """A message stays here until the member opens the conversation (which marks its note under the bell as read)."""
    from . import conversations

    for c in conversations.unread(member):
        who = c.offer.unit.name if c.member_id == member.pk else c.member.display_name
        yield Waiting(
            _("%(who)s wrote to you about %(what)s") % {"who": who, "what": c.offer.item.name},
            reverse("market:conversation", args=[c.pk]),
            _("Read it and answer."),
            BUY if c.member_id == member.pk else WORK,
            "message",
            do=_("Read"),
        )


def _work(unit, anchor=""):
    return reverse("market:work", args=[unit.slug]) + (f"#{anchor}" if anchor else "")


def _hours(anchor):
    """The question "How long did it take?" on the page "Enter my hours" (P15.T34)."""
    return reverse("units:my_hours") + f"#{anchor}"


def for_worker(member):
    units = {u.pk: u for u in unit_services.works_in(member, ending=True)}  # by number, so that a row finds its unit
    if not units:
        return
    yield from _jobs(member, units)
    yield from _sessions(member)
    yield from _batches(units)
    yield from _hand_over(units)
    yield from _needed_things(member, units)


def _jobs(member, units):
    now = timezone.now()
    jobs = Job.objects.filter(
        Q(offer__unit__in=list(units), status="asked") | Q(provider=member, status="booked", starts_at__lte=now)
    )
    for job in jobs.select_related("offer__item", "customer").order_by("starts_at", "created_at"):
        unit = units.get(job.offer.unit_id) or job.offer.unit
        words = {"who": job.customer.display_name, "what": job.offer.item.name, "long": hm(job.minutes)}
        if job.status == "asked":
            wish = " ".join(w for w in (day(job.wished_date), str(job.get_wished_time_display() or "")) if w)
            line = _("Say yes, propose another time, or say no.")
            line = f"{_('Wished')}: {wish}. {line}" if job.wished_date else line
            title, url = _("%(who)s asks for %(long)s of %(what)s") % words, _work(unit, f"job-{job.pk}")
            yield Waiting(title, url, line, WORK, "calendar", do=_("Answer"))
        else:
            title = _("%(what)s for %(who)s: how long did it take?") % words
            line = _("Agreed: %(when)s, %(long)s. Enter your hours when you are finished.")
            line = line % {"when": daytime(job.starts_at), "long": hm(job.minutes)}
            yield Waiting(title, _hours(f"job-{job.pk}"), line, WORK, "clock", do=_("Enter hours"))


def _sessions(member):
    slots = ServiceSlot.objects.filter(provider=member, status__in=("open", "full"), starts_at__lte=timezone.now())
    slots = slots.annotate(n=Count("bookings", filter=Q(bookings__status="booked"))).filter(n__gt=0)
    for slot in slots.select_related("offer__item", "offer__unit").order_by("starts_at", "id"):
        yield Waiting(
            _("Did %(what)s take place?") % {"what": slot.offer.item.name},
            _hours(f"slot-{slot.pk}"),
            _("%(when)s. Say yes when it is over, then your hours count.")
            % {"when": capfirst(daytime(slot.starts_at))},
            WORK,
            "clock",
            do=_("Answer"),
        )


def _open_batches(units, *statuses):
    orders = ProductionOrder.objects.filter(offer__unit__in=list(units), status__in=statuses)
    return orders.select_related("offer__item").order_by("due_date", "id")


def _start_by(po):
    """The last day to begin, so that the batch is ready when it was promised."""
    return po.due_date - timedelta(days=po.offer.cycle_days or 0)


def _batches(units):
    today = timezone.localdate()
    for po in _open_batches(units, "open", "started"):
        words = {"things": f"{qty(po.quantity)} × {po.offer.item.name}", "day": day(po.due_date)}
        if po.status == "started":
            title, url = _("%(things)s: are they finished?") % words, _hours(f"batch-{po.pk}")
            line = _("Say how many you made, and enter your hours.")
            yield Waiting(title, url, line, WORK, "clock", do=_("Enter hours"))
        elif _start_by(po) <= today + START_AHEAD:
            title, url = _("Make %(things)s until %(day)s") % words, _work(units[po.offer.unit_id], f"order-{po.pk}")
            yield Waiting(title, url, _("Press Start when you begin."), WORK, "box", do=_("Look at it"))
    for po in to_enter.without_hours(list(units)):
        things = f"{qty(po.quantity_done)} × {po.offer.item.name}"
        title = _("%(things)s: how long did you work on it?") % {"things": things}
        line = _("Finished: %(day)s") % {"day": day(po.done_at)}
        yield Waiting(title, _hours(f"batch-{po.pk}"), line, WORK, "clock", do=_("Enter hours"))


def _hand_over(units):
    lines = OrderLine.objects.filter(offer__unit__in=list(units), status__in=("ready", "from_stock"))
    lines = lines.exclude(order__kind="outside").select_related("offer__item", "order__buyer", "shipment")
    for line in lines:
        ship = getattr(line, "shipment", None)
        words = {"things": _things(line), "who": line.order.buyer.display_name}
        unit = units[line.offer.unit_id]
        if ship is None or ship.mode == "pickup":
            title = _("%(who)s comes to collect %(things)s") % words
            url, text = _work(unit, f"line-{line.pk}"), _("Press the button when they have it.")
        elif ship.status == "failed":
            title = _("%(things)s for %(who)s did not arrive well") % words
            url, text = _work(unit, f"ship-{ship.pk}"), _("Say what you will do about it.")
        elif ship.status == "planned":
            title = _("Send %(things)s to %(who)s") % words
            url, text = _work(unit, f"ship-{ship.pk}"), _("Look at how it is sent, then press the button.")
        else:
            continue
        yield Waiting(title, url, text, WORK, "box", do=_("Look at it"))


def _needed_things(member, units):
    from . import supplies

    # Somebody who works alone and brings a thing for their own work does not have to promise it to themselves.
    alone = {pk for pk, unit in units.items() if unit_services.works_alone(unit)}
    owners = ("production_order__offer__unit", "job__offer__unit", "slot__offer__unit", "supply__offer__unit")
    bring = InputRequest.objects.filter(provided_by=member, source="own_free", status="open")
    for r in bring.select_related("item", *owners):
        unit = r.consumer_unit
        if unit.pk in alone or unit.pk not in units:
            continue
        title = _("Bring %(q)s %(what)s to %(unit)s") % {"q": qty(r.quantity), "what": r.item.name, "unit": unit.name}
        yield Waiting(title, _work(unit, f"need-{r.pk}"), _("Say that you will bring it."), WORK, "box", do=_("Answer"))
    wanted = InputRequest.objects.filter(
        supplier_offer__unit__in=list(units), source="unicorn", status__in=("open", "confirmed")
    )
    for r in wanted.select_related("item", "supplier_offer", *owners).order_by("due_date"):
        words = {"what": r.item.name, "unit": r.consumer_unit.name, "day": day(r.due_date), "q": qty(r.quantity)}
        if r.for_a_service:
            title, text = _("%(what)s for %(unit)s until %(day)s") % words, _("Enter your hours when it is done.")
            url, word = _hours(f"need-{r.pk}"), _("Enter hours")
        else:
            title = _("Bring %(q)s %(what)s to %(unit)s until %(day)s") % words
            text = _("Press the button when they have it.")
            url, word = _work(units[r.supplier_offer.unit_id], f"need-{r.pk}"), _("Look at it")
        yield Waiting(title, url, text, WORK, "box", do=word)
    ids = list(units)
    here = InputRequest.objects.filter(
        Q(production_order__offer__unit__in=ids)
        | Q(job__offer__unit__in=ids)
        | Q(slot__offer__unit__in=ids)
        | Q(supply__unit__in=ids)
    )
    for r in here.filter(status="delivered").select_related("item", *owners):
        title = _("Did you get %(q)s %(what)s?") % {"q": qty(r.quantity), "what": r.item.name}
        url = _work(r.consumer_unit, f"need-{r.pk}")
        yield Waiting(title, url, _("Say yes when it is there."), WORK, "box", do=_("Answer"))
    for unit in units.values():
        if not unit_services.can_edit_unit(member, unit):
            continue
        for s in supplies.questions(unit):
            title = _("%(what)s: how long does it really last?") % {"what": s.item.name}
            line = _("Look at the number and choose.")
            yield Waiting(title, _work(unit, "things"), line, WORK, "bulb", do=_("Look at it"))


def coming(member, until):
    now = timezone.now()
    jobs = Job.objects.filter(status="booked", starts_at__gt=now, starts_at__lte=until)
    for job in jobs.filter(provider=member).select_related("offer__item", "offer__unit", "customer"):
        title = _("%(what)s for %(who)s") % {"what": job.offer.item.name, "who": job.customer.display_name}
        yield Coming(job.starts_at, title, _work(job.offer.unit, f"job-{job.pk}"), hm(job.minutes), WORK)
    orders = reverse("market:my_orders")
    for job in jobs.filter(customer=member).select_related("offer__item", "offer__unit", "provider"):
        title = _("%(who)s comes: %(what)s") % {"what": job.offer.item.name, "who": _who(job)}
        yield Coming(job.starts_at, title, f"{orders}#job-{job.pk}", hm(job.minutes), BUY)
    units = {u.pk: u for u in unit_services.works_in(member, ending=True)}
    for po in _open_batches(units, "open"):
        start = _start_by(po)
        if timezone.localdate() + START_AHEAD < start <= timezone.localtime(until).date():
            title = _("Start with %(things)s") % {"things": f"{qty(po.quantity)} × {po.offer.item.name}"}
            line = _("It should be ready on %(day)s.") % {"day": day(po.due_date)}
            url = _work(units[po.offer.unit_id], f"order-{po.pk}")
            yield Coming(waiting.start_of(start), title, url, line, WORK, all_day=True)
    slots = ServiceSlot.objects.filter(provider=member, status__in=("open", "full"))
    slots = slots.filter(starts_at__gt=now, starts_at__lte=until)
    slots = slots.annotate(n=Count("bookings", filter=Q(bookings__status="booked")))
    for slot in slots.select_related("offer__item", "offer__unit"):
        line = _("%(n)s people come") % {"n": slot.n} if slot.n else _("nobody has booked yet")
        yield Coming(slot.starts_at, slot.offer.item.name, _work(slot.offer.unit, f"slot-{slot.pk}"), line, WORK)
    bookings = Booking.objects.filter(customer=member, status="booked")
    bookings = bookings.filter(slot__starts_at__gt=now, slot__starts_at__lte=until)
    for b in bookings.select_related("slot__offer__item", "slot__offer__unit"):
        offer = b.slot.offer
        yield Coming(b.slot.starts_at, offer.item.name, f"{orders}#booking-{b.pk}", offer.unit.name, BUY)
    lines = OrderLine.objects.filter(order__buyer=member, status__in=("placed", "in_production"))
    lines = lines.filter(due_date__gte=now.date(), due_date__lte=until.date())
    for line in lines.select_related("offer__item"):
        when = waiting.start_of(line.due_date)
        yield Coming(when, _things(line), f"{orders}#line-{line.pk}", _("should be ready"), BUY, all_day=True)


def register():
    waiting.register(for_worker, coming)
    waiting.register(messages)
    waiting.register(for_customer)
