"""Things in use: a needed thing that lasts for several jobs, or is needed once a month or once a year (owner,
2026-12-25, P15.T29; docs/04 section 5).

One of them serves all the work of a unit that needs it. It is asked for with the first work that needs it, like any
other input: from another unit, or on the purchase list for the trade fund (HF-4). Its share is already in the price of
every job, hour, session or batch (`OfferInput.quantity_per_use`), and that share comes from the recipe alone, so
neither asking for a thing nor a quiet month ever moves a price (HF-3).
"""

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.catalogue import services as catalogue
from apps.catalogue import words
from apps.catalogue.models import OfferInput
from apps.core import audit
from apps.rules.services import get_param
from apps.units import services as unit_services
from apps.units.models import Unit

from . import services
from .models import Job, ProductionOrder, RunningSupply, ServiceSlot
from .services import MarketError

DAYS_TO_REPORT = 7  # work of a month that is over can still be reported this long before the month is compared


def _next_month(day):
    return (day.replace(day=1) + timedelta(days=32)).replace(day=1)


def _span(rhythm, day):
    """From when until when one thing serves. A month is the calendar month; a year runs from the month of the first
    work that needed it."""
    if rhythm == "month":
        return day.replace(day=1), _next_month(day) - timedelta(days=1)
    if rhythm == "year":
        start = day.replace(day=1)
        return start, start.replace(year=start.year + 1) - timedelta(days=1)
    return day, None


def current(unit, item, rhythm, day):
    """The thing in use that serves the work of `day`, or None."""
    rows = RunningSupply.objects.filter(unit=unit, item=item, rhythm=rhythm, status="in_use")
    if rhythm != "lasting":
        rows = rows.filter(starts_on__lte=day, ends_on__gte=day)
    return rows.order_by("starts_on", "id").first()


def ensure(row, day, depth=0) -> RunningSupply:
    """The thing that serves this needed row on `day`. If none is in use, one is asked for now."""
    unit = row.offer.unit
    with transaction.atomic():
        supply = current(unit, row.item, row.rhythm, day)
        if supply is None or supply.quantity < row.quantity_per_batch:
            type(unit).objects.select_for_update().get(pk=unit.pk)  # two jobs agreed at the same moment ask once
            supply = current(unit, row.item, row.rhythm, day)
        if supply is None:
            start, end = _span(row.rhythm, day)
            supply = RunningSupply.objects.create(
                unit=unit, item=row.item, offer=row.offer, rhythm=row.rhythm, starts_on=start, ends_on=end
            )
            audit.record("system", "supply.started", supply, item=row.item_id, rhythm=row.rhythm)
        missing = row.quantity_per_batch - supply.quantity
        if missing > 0:
            supply.quantity += missing
            supply.save(update_fields=["quantity"])
            services._make_request({"supply": supply}, row.offer, row, missing, day, depth)
            if row.rhythm == "year":
                drop_unneeded(unit)  # this earlier year may cover the work that a later one was asked for
        return supply


def _work_ahead(unit):
    """The agreed work of a unit that still has to be done and needs something that lasts: [(day, row)], first first."""
    rows = {}
    for row in OfferInput.objects.filter(offer__unit=unit).exclude(rhythm="").select_related("item", "offer__unit"):
        rows.setdefault(row.offer_id, []).append(row)
    if not rows:
        return []
    days = []
    for job in Job.objects.filter(offer__in=rows, status="booked"):
        days.append((services._local(job.starts_at).date(), job.offer_id))
    slots = ServiceSlot.objects.filter(offer__in=rows, status__in=["open", "full"], bookings__status="booked")
    for slot in slots.distinct():
        days.append((services._local(slot.starts_at).date(), slot.offer_id))
    for po in ProductionOrder.objects.filter(offer__in=rows, status__in=["open", "started"], quantity__gt=0):
        days.append((po.due_date, po.offer_id))
    return [(day, row) for day, offer_id in sorted(days) for row in rows[offer_id]]


def drop_unneeded(unit) -> int:
    """Work was cancelled: a thing that no agreed work needs any more is not asked for, unless it is on its way."""
    waiting = [
        s
        for s in RunningSupply.objects.filter(unit=unit, status="in_use", used_share=0)
        if not any(r.on_its_way for r in s.requests.select_related("purchase_need"))
    ]
    if not waiting:
        return 0
    needed = {current(unit, row.item, row.rhythm, day) for day, row in _work_ahead(unit)}
    count = 0
    for supply in waiting:
        if supply in needed:
            continue
        for request in supply.requests.exclude(status="cancelled"):
            services._cancel_request(request)
        supply.status = "cancelled"
        supply.save(update_fields=["status"])
        audit.record("system", "supply.not_needed", supply)
        count += 1
    return count


def count_use(offer, day, **done):
    """Work was done: `job`, `hour`, `session` or `batch` = how many. Each thing it needed has done its share."""
    for row in offer.inputs.exclude(rhythm="").select_related("item", "offer__item", "offer__unit"):
        amount = Decimal(done.get(row.counted_in) or 0)
        supply = current(offer.unit, row.item, row.rhythm, day)
        if supply is None or amount <= 0 or supply.quantity <= 0:
            continue
        share = (amount * row.quantity_per_use / supply.quantity).quantize(Decimal("0.000001"))
        RunningSupply.objects.filter(pk=supply.pk).update(used_share=F("used_share") + share)


def is_there(row) -> bool:
    """Whether the thing of this row is already in the unit's hands, so that an order need not wait for it."""
    supply = current(row.offer.unit, row.item, row.rhythm, services.today())
    if supply is None:
        return False
    return any(r.arrived for r in supply.requests.exclude(status="cancelled").select_related("purchase_need"))


# --- "It is finished" ---


def finish(member, supply, broke=False) -> RunningSupply:
    """A worker says that the thing is used up, or that it broke or was lost.

    Used up: from now on the recipe counts with the work it really did (owner: "estimate, corrected by real use").
    Broken or lost says nothing about that. A new one is asked for now when agreed work needs it, else with the next.
    """
    with transaction.atomic():
        supply = _lock(supply)
        services._need_worker(member, supply.unit)
        if supply.status != "in_use":
            raise MarketError(_("This was already marked as finished."))
        requests = list(supply.requests.exclude(status="cancelled").select_related("purchase_need"))
        if requests and not any(r.on_its_way for r in requests):
            raise MarketError(_("It has not arrived yet, so it cannot be finished."))
        supply.status, supply.finished_at, supply.broke = "finished", timezone.now(), broke
        supply.save(update_fields=["status", "finished_at", "broke"])
        audit.record(member.number, "supply.finished", supply, broke=broke, used=str(supply.used_share))
        if supply.rhythm == "lasting" and not broke and supply.used_share > 0:
            catalogue.correct_lasts_for(supply.unit, supply.item, supply.rhythm, supply.used_share, member.number)
        for day, row in _work_ahead(supply.unit):
            if row.item_id == supply.item_id and row.rhythm == supply.rhythm:
                ensure(row, day)
                break
        return supply


def _lock(supply):
    return RunningSupply.objects.select_for_update().select_related("unit", "item", "offer__item").get(pk=supply.pk)


# --- Expected and real work of a month or a year ---


def close_ended(day=None) -> int:
    """Daily: months and years that are over end by themselves, and their real work is compared with the expected.

    Things that no agreed work needs any more (their recipe changed) are given back too.
    """
    day = day or services.today()
    for unit in Unit.objects.filter(things_in_use__status="in_use", things_in_use__used_share=0).distinct():
        with transaction.atomic():
            drop_unneeded(unit)
    count = 0
    ended = RunningSupply.objects.filter(status="in_use", ends_on__lt=day - timedelta(days=DAYS_TO_REPORT))
    for supply in ended:
        with transaction.atomic():
            supply = _lock(supply)
            supply.status, supply.finished_at = "finished", timezone.now()
            supply.save(update_fields=["status", "finished_at"])
            _compare(supply)
            count += 1
    return count


def _compare(supply):
    """Tell the unit when the real work of the last months was far from what its recipe expects, always to one side.

    A yearly thing is compared after its year. It is only a notice (HF-15): the unit takes the real number or keeps
    its own.
    """
    limit = Decimal(str(get_param("governance.plausibility.deviation")))
    wanted = 1 if supply.rhythm == "year" else get_param("governance.plausibility.months")
    last = list(
        RunningSupply.objects.filter(
            unit=supply.unit, item=supply.item, rhythm=supply.rhythm, status="finished", broke=False, told_at=None
        ).order_by("-starts_on", "-id")[:wanted]
    )
    shares = [s.used_share for s in last]
    if len(last) < wanted or not (all(x > 1 + limit for x in shares) or all(x < 1 - limit for x in shares)):
        return
    factor = sum(shares) / len(shares)
    if factor <= 0:
        return  # no work at all in this time: nothing to learn from it
    RunningSupply.objects.filter(pk__in=[s.pk for s in last]).update(told_at=timezone.now())
    supply.real_factor = factor.quantize(Decimal("0.000001"))
    supply.save(update_fields=["real_factor"])
    audit.record("system", "supply.far_from_expected", supply, factor=str(supply.real_factor))
    _tell(supply)


def _tell(supply):
    from django.urls import reverse

    from apps.core.notify import notify

    boss = unit_services.responsible(supply.unit)
    if boss is None:
        return
    words = {"item": supply.item.name, "unit": supply.unit.name}
    if supply.real_factor > 1:
        text = _(
            "%(unit)s did much more work with %(item)s than expected, so its price holds too much of it. You can "
            "take the real number with one press."
        )
    else:
        text = _(
            "%(unit)s did much less work with %(item)s than expected, so its price holds too little of it. You can "
            "take the real number with one press."
        )
    notify(boss.member, text % words, reverse("market:work", args=[supply.unit.slug]) + "#things", email=True)


def answer_real(member, supply, take) -> RunningSupply:
    """The contact person takes the real number into the recipe, or keeps the expected one."""
    with transaction.atomic():
        supply = _lock(supply)
        if not unit_services.can_edit_unit(member, supply.unit):
            raise MarketError(_("Only the unit's responsible or council can change its offers."))
        if supply.real_factor is None:
            raise MarketError(_("This was already answered."))
        factor, supply.real_factor = supply.real_factor, None
        supply.save(update_fields=["real_factor"])
        if take:
            catalogue.correct_lasts_for(supply.unit, supply.item, supply.rhythm, factor, member.number)
        else:
            audit.record(member.number, "supply.expected_kept", supply)
        return supply


# --- What the Work page shows ---


def with_numbers(supply):
    """Adds how much work the thing has done and is expected to do, counted in jobs, hours, sessions or batches."""
    rows = OfferInput.objects.filter(offer__unit=supply.unit, item=supply.item, rhythm=supply.rhythm)
    rows = rows.exclude(offer__status="retired").select_related("offer__item")
    row = min(rows, key=lambda r: (r.offer_id != supply.offer_id, r.offer.status != "active", r.pk), default=None)
    supply.counted_in = row.counted_in if row else ""
    supply.expected = row.lasts_for if row else None
    supply.done = (supply.used_share * row.lasts_for).quantize(Decimal("0.1")) if row and row.lasts_for else None
    supply.percent = min(100, int(supply.used_share * 100))
    supply.expected_words = words.work(supply.expected, supply.counted_in) if supply.expected else ""
    supply.arrived = any(r.arrived for r in supply.requests.exclude(status="cancelled").select_related("purchase_need"))
    return supply


def in_use(unit) -> list:
    """The things a unit uses now or has asked for: what lasts first, then this month's and this year's."""
    found = RunningSupply.objects.filter(unit=unit, status="in_use").select_related("item", "unit")
    today = services.today()
    return [with_numbers(s) for s in found.order_by("rhythm", "starts_on") if s.ends_on is None or s.ends_on >= today]


def questions(unit) -> list:
    """The things whose real work was very different, with the number the recipe would get."""
    found = RunningSupply.objects.filter(unit=unit, real_factor__isnull=False).select_related("item", "unit")
    result = []
    for supply in found:
        with_numbers(supply)
        if supply.expected:
            real = max(Decimal("0.1"), (supply.expected * supply.real_factor).quantize(Decimal("0.1")))
            supply.real_words = words.work(real, supply.counted_in)
            result.append(supply)
    return result


def register():
    catalogue.THING_IS_THERE_HOOK = is_there
