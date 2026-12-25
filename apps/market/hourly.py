"""Services by the hour: jobs (owner, 2026-12-20, P15.T23 and T24; docs/06 section 4).

The customer chooses the hours of a job within the offer's least and most. The price of an hour and the part once
per job are fixed when the job is asked for (HF-3), and the UNIQ are held. The provider reports the real hours:
fewer are charged as they are, the rest is released; more are charged only when the customer accepts them. The held
UNIQ go to Fund 1, and the provider is paid the hours by Fund 2: UNIQ never move between members (HF-5).
"""

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.catalogue import services as catalogue
from apps.core import audit
from apps.core.jobs import enqueue
from apps.core.money import uniq
from apps.core.notify import notify
from apps.ledger import services as ledger
from apps.rules.services import get_param
from apps.units import services as unit_services

from . import supplies
from .models import Job
from .services import (
    BERLIN,
    MarketError,
    _need_pay_rule,
    _need_worker,
    can_buy,
    give_back_service_inputs,
    request_service_inputs,
    today,
)


def _hm(minutes):
    return f"{minutes // 60}:{minutes % 60:02d}"


def price_for(job, minutes) -> Decimal:
    """The price of `minutes` of this job, at the prices fixed when it was asked for."""
    if job.free:
        return Decimal(0)
    return uniq(Decimal(minutes) / 60 * job.price_per_hour + job.price_per_job)


def _lock(job):
    return Job.objects.select_for_update().select_related("offer__item", "offer__unit", "customer").get(pk=job.pk)


def _tell_customer(job, text):
    notify(job.customer, text, reverse("market:my_orders"), email=True)


def _tell_unit(job, text):
    url = reverse("market:work", args=[job.offer.unit.slug])
    if job.provider_id:
        notify(job.provider, text, url, email=True)
        return
    for w in unit_services.workers(job.offer.unit):
        notify(w.member, text, url, email=True)


def _words(job):
    return {"item": job.offer.item.name, "unit": job.offer.unit.name, "time": _hm(job.minutes)}


def _check_minutes(offer, minutes):
    if not isinstance(minutes, int) or minutes <= 0:
        raise MarketError(_("Please choose how many hours."))
    low, high = offer.job_min_minutes, offer.job_max_minutes or offer.job_min_minutes
    if not low <= minutes <= high:
        raise MarketError(
            _("A job of this offer takes between %(low)s and %(high)s hours.") % {"low": _hm(low), "high": _hm(high)}
        )


def _check_start(starts_at):
    if starts_at is None or starts_at <= timezone.now():
        raise MarketError(_("The start must be in the future."))


def _hold(job, amount):
    """Hold the price of the agreed hours (nothing for a social unit's job)."""
    if job.free or amount <= 0:
        return None
    try:
        return ledger.place_hold(
            job.customer,
            amount,
            _("Job: %(time)s of %(item)s with %(unit)s") % _words(job),
            ref=job,
        )
    except ledger.LedgerError:
        raise MarketError(_("Not enough UNIQ available")) from None


def _release(job, reason):
    if job.hold_id and job.hold.status == "active":
        ledger.release_hold(job.hold, reason)


def ask_job(customer, offer, minutes, wished_date=None, wished_time="", note="", acted_by=None) -> Job:
    """The customer asks for a job of `minutes`. The UNIQ for those hours are held until it is done."""
    _need_pay_rule()
    if not can_buy(customer):
        raise MarketError(_("Only members can book. Please finish joining first."))
    if not offer.is_job or offer.booking_mode != "ask":
        raise MarketError(_("This service is not booked by asking for a job."))
    if offer.status != "active" or offer.unit.status not in ("trial", "open"):
        raise MarketError(_("This offer is not available now."))
    if offer.values_computed_at is None:
        raise MarketError(_("This offer has no price yet."))
    if unit_services.is_worker(customer, offer.unit):
        raise MarketError(_("You cannot book your own unit's work."))
    _check_minutes(offer, minutes)
    if wished_date is not None and wished_date < today():
        raise MarketError(_("The wished day has passed."))
    if wished_time not in dict(Job.PARTS_OF_DAY):
        wished_time = ""
    return _new_job(customer, offer, minutes, note, acted_by, wished_date=wished_date, wished_time=wished_time)


def _new_job(customer, offer, minutes, note, acted_by, **extra):
    free = offer.unit.kind == "social"
    with transaction.atomic():
        job = Job(
            offer=offer,
            customer=customer,
            minutes=minutes,
            note=(note or "").strip()[:500],
            travel_minutes=offer.travel_minutes if offer.place == "customer" else 0,
            price_per_hour=offer.value_total,
            price_per_job=offer.value_per_job,
            price_uniq=Decimal(0),
            free=free,
            acted_by=acted_by,
            **extra,
        )
        job.price_uniq = price_for(job, minutes)
        job.save()
        job.hold = _hold(job, job.price_uniq)
        job.save(update_fields=["hold"])
        audit.record(customer.number, "job.asked", job, minutes=minutes, price=str(job.price_uniq))
        unit_services.touch(offer.unit)
    return job


# --- Free times (P15.T24) ---


def _need_free_time_offer(offer):
    if not offer.is_job or offer.booking_mode != "free_time":
        raise MarketError(_("This service is not booked in free times."))
    if offer.status != "active" or offer.unit.status not in ("trial", "open"):
        raise MarketError(_("This offer is not available now."))


def _busy(provider, starts_at, ends_at, exclude_job=None):
    """Whether the provider has an agreed job or a session that overlaps this time."""
    from .models import ServiceSlot

    jobs = Job.objects.filter(provider=provider, status__in=["booked", "done"], starts_at__lt=ends_at)
    if exclude_job is not None:
        jobs = jobs.exclude(pk=exclude_job.pk)
    for job in jobs.filter(starts_at__gte=starts_at - timedelta(days=1)):
        if job.starts_at + timedelta(minutes=job.minutes + job.travel_minutes) > starts_at:
            return True
    return ServiceSlot.objects.filter(
        provider=provider, status__in=["open", "full"], starts_at__lt=ends_at, ends_at__gt=starts_at
    ).exists()


def add_free_time(provider, offer, starts_at, ends_at):
    """The provider marks a time when they are free for jobs of this offer."""
    from .models import FreeTime

    with transaction.atomic():
        _need_free_time_offer(offer)
        _need_worker(provider, offer.unit)
        _check_start(starts_at)
        if ends_at <= starts_at:
            raise MarketError(_("The free time must end after it starts."))
        if (ends_at - starts_at) < timedelta(minutes=offer.job_min_minutes or 0):
            raise MarketError(_("The free time is shorter than the shortest job."))
        if FreeTime.objects.filter(
            provider=provider, removed=False, starts_at__lt=ends_at, ends_at__gt=starts_at
        ).exists():
            raise MarketError(_("You already marked a free time then."))
        free = FreeTime.objects.create(offer=offer, provider=provider, starts_at=starts_at, ends_at=ends_at)
        audit.record(provider.number, "free_time.added", free)
        unit_services.touch(offer.unit)
        return free


def add_weekly_free_times(provider, offer, starts_at, ends_at, weeks):
    """'Every Saturday 9:00 to 15:00 for 4 weeks': the same local times each week, also across the clock change."""
    if not 1 <= weeks <= 52:
        raise MarketError(_("Please choose between 1 and 52 weeks."))
    start, end = starts_at.astimezone(BERLIN), ends_at.astimezone(BERLIN)
    with transaction.atomic():
        return [
            add_free_time(provider, offer, start + timedelta(weeks=i), end + timedelta(weeks=i)) for i in range(weeks)
        ]


def remove_free_time(provider, free):
    with transaction.atomic():
        _need_worker(provider, free.offer.unit)
        if free.jobs.filter(status__in=["booked", "done"]).exists():
            raise MarketError(_("A job is agreed in this free time. Cancel it first."))
        free.removed = True
        free.save(update_fields=["removed"])
        audit.record(provider.number, "free_time.removed", free)
        return free


def open_free_times(offer, days=28):
    """The coming free times of an offer, each with the jobs already agreed in it."""
    from .models import FreeTime

    now = timezone.now()
    found = list(
        FreeTime.objects.filter(offer=offer, removed=False, ends_at__gt=now, starts_at__lt=now + timedelta(days=days))
        .select_related("provider")
        .order_by("starts_at")
    )
    for free in found:
        free.taken = list(free.jobs.filter(status__in=["booked", "done"]).order_by("starts_at"))
    return found


def pick_free_time(customer, free, starts_at, minutes, note="", acted_by=None) -> Job:
    """The customer picks a start and the hours in a free time; the job is agreed at once and the UNIQ are held."""
    _need_pay_rule()
    offer = free.offer
    if not can_buy(customer):
        raise MarketError(_("Only members can book. Please finish joining first."))
    _need_free_time_offer(offer)
    if free.removed:
        raise MarketError(_("This free time is no longer offered."))
    if offer.values_computed_at is None:
        raise MarketError(_("This offer has no price yet."))
    if unit_services.is_worker(customer, offer.unit):
        raise MarketError(_("You cannot book your own unit's work."))
    _check_minutes(offer, minutes)
    _check_start(starts_at)
    travel = offer.travel_minutes if offer.place == "customer" else 0
    ends_at = starts_at + timedelta(minutes=minutes + travel)
    if starts_at < free.starts_at or ends_at > free.ends_at:
        raise MarketError(_("The job, with the travel, must fit in the free time."))
    with transaction.atomic():
        from .models import FreeTime

        free = FreeTime.objects.select_for_update().get(pk=free.pk)  # one booking at a time per free time
        if _busy(free.provider, starts_at, ends_at):
            raise MarketError(_("The provider is already busy at this time. Please choose another start."))
        job = _new_job(
            customer,
            offer,
            minutes,
            note,
            acted_by,
            provider=free.provider,
            free_time=free,
            starts_at=starts_at,
            status="booked",
            agreed_at=timezone.now(),
        )
        _tell_unit(
            job,
            _("%(item)s booked for %(time)s hours on %(when)s.")
            % {**_words(job), "when": f"{starts_at.astimezone(BERLIN):%Y-%m-%d %H:%M}"},
        )
        request_service_inputs(job=job)  # what the job needs is asked for now (P15.T26)
        return job


def accept_job(job, provider, starts_at) -> Job:
    """A worker of the unit takes the job at an agreed start."""
    with transaction.atomic():
        job = _lock(job)
        _need_worker(provider, job.offer.unit)
        if job.status != "asked":
            raise MarketError(_("This job is not waiting for an answer."))
        _check_start(starts_at)
        if _busy(provider, starts_at, starts_at + timedelta(minutes=job.minutes + job.travel_minutes)):
            raise MarketError(_("You already have a job or a session at this time."))
        job.provider, job.starts_at, job.status, job.agreed_at = provider, starts_at, "booked", timezone.now()
        job.save(update_fields=["provider", "starts_at", "status", "agreed_at"])
        audit.record(provider.number, "job.accepted", job)
        request_service_inputs(job=job)  # what the job needs is asked for now (P15.T26)
        _tell_customer(
            job,
            _("%(unit)s will do your %(item)s (%(time)s hours) on %(when)s.")
            % {**_words(job), "when": f"{starts_at.astimezone(BERLIN):%Y-%m-%d %H:%M}"},
        )
        return job


def propose_job(job, provider, starts_at, minutes=None, note="") -> Job:
    """The provider proposes another start, other hours, or both. The customer accepts or declines."""
    with transaction.atomic():
        job = _lock(job)
        _need_worker(provider, job.offer.unit)
        if job.status != "asked":
            raise MarketError(_("This job is not waiting for an answer."))
        _check_start(starts_at)
        minutes = job.minutes if minutes in (None, "") else minutes
        _check_minutes(job.offer, minutes)
        job.provider, job.proposed_starts_at, job.proposed_minutes = provider, starts_at, minutes
        job.proposal_note, job.status = (note or "").strip()[:300], "proposed"
        job.save(update_fields=["provider", "proposed_starts_at", "proposed_minutes", "proposal_note", "status"])
        audit.record(provider.number, "job.proposed", job, minutes=minutes)
        _tell_customer(
            job,
            _("%(unit)s proposes %(hours)s hours on %(when)s for your %(item)s. Please accept or decline.")
            % {**_words(job), "hours": _hm(minutes), "when": f"{starts_at.astimezone(BERLIN):%Y-%m-%d %H:%M}"},
        )
        return job


def answer_proposal(job, customer, yes) -> Job:
    """Yes: the job is agreed with the proposed start and hours (the hold follows the hours). No: it is cancelled."""
    with transaction.atomic():
        job = _lock(job)
        if job.customer_id != customer.pk:
            raise MarketError(_("This is not your job."))
        if job.status != "proposed":
            raise MarketError(_("There is no proposal to answer."))
        if not yes:
            job.status = "cancelled"
            job.save(update_fields=["status"])
            _release(job, _("The customer declined the proposal"))
            audit.record(customer.number, "job.proposal_declined", job)
            _tell_unit(job, _("The customer declined your proposal for %(item)s.") % _words(job))
            return job
        if job.proposed_minutes != job.minutes:
            price = price_for(job, job.proposed_minutes)
            old = job.hold
            if old is not None:
                ledger.release_hold(old, _("The hours of the job changed"))
            job.minutes, job.price_uniq = job.proposed_minutes, price
            try:
                job.hold = _hold(job, price)
            except MarketError:
                raise MarketError(_("Not enough UNIQ available for these hours.")) from None
        job.starts_at, job.status, job.agreed_at = job.proposed_starts_at, "booked", timezone.now()
        job.save(update_fields=["minutes", "price_uniq", "hold", "starts_at", "status", "agreed_at"])
        audit.record(customer.number, "job.proposal_accepted", job)
        request_service_inputs(job=job)  # what the job needs is asked for now (P15.T26)
        _tell_unit(job, _("The customer accepted your proposal for %(item)s.") % _words(job))
        return job


def decline_job(job, provider, reason="") -> Job:
    """The provider cannot do it. The held UNIQ are released."""
    with transaction.atomic():
        job = _lock(job)
        _need_worker(provider, job.offer.unit)
        if job.status not in ("asked", "proposed"):
            raise MarketError(_("This job can no longer be declined."))
        job.status = "declined"
        job.save(update_fields=["status"])
        _release(job, _("The provider declined the job"))
        audit.record(provider.number, "job.declined", job)
        text = _("%(unit)s cannot do your %(item)s. Your UNIQ are free again.") % _words(job)
        if (reason or "").strip():
            text += " " + (reason or "").strip()[:200]
        _tell_customer(job, text)
        return job


def cancel_job(job, member) -> Job:
    """The customer cancels before the start, or the provider cancels an agreed job before the start."""
    with transaction.atomic():
        job = _lock(job)
        by_customer = job.customer_id == member.pk
        if not by_customer:
            _need_worker(member, job.offer.unit)
        allowed = ("asked", "proposed", "booked") if by_customer else ("booked",)
        if job.status not in allowed or (job.starts_at and job.starts_at <= timezone.now()):
            raise MarketError(_("This job can no longer be cancelled."))
        job.status = "cancelled"
        job.save(update_fields=["status"])
        _release(job, _("Cancelled by the customer") if by_customer else _("Cancelled by the provider"))
        audit.record(member.number, "job.cancelled", job)
        if by_customer:
            _tell_unit(job, _("The customer cancelled the %(item)s.") % _words(job))
        else:
            _tell_customer(job, _("%(unit)s cancelled your %(item)s. Your UNIQ are free again.") % _words(job))
        give_back_service_inputs(job=job)
        return job


def report_done(job, provider, real_minutes) -> Job:
    """After the start, the provider reports the real hours. The customer then confirms."""
    with transaction.atomic():
        job = _lock(job)
        _need_worker(provider, job.offer.unit)
        if job.status != "booked":
            raise MarketError(_("This job is not agreed."))
        if job.starts_at > timezone.now():
            raise MarketError(_("This job has not started yet."))
        if not isinstance(real_minutes, int) or not 1 <= real_minutes <= 24 * 60:
            raise MarketError(_("Please enter the hours you worked."))
        job.provider = job.provider or provider
        job.real_minutes, job.status, job.done_at = real_minutes, "done", timezone.now()
        job.save(update_fields=["provider", "real_minutes", "status", "done_at"])
        audit.record(provider.number, "job.done", job, real=real_minutes)
        day = job.starts_at.astimezone(BERLIN).date()
        supplies.count_use(job.offer, day, job=1, hour=Decimal(real_minutes) / 60)
        hours = get_param("economy.services.customer_confirm_hours")
        enqueue(
            "market.auto_confirm_job",
            {"job": job.pk},
            run_after=timezone.now() + timedelta(hours=hours),
            dedupe_key=f"market.auto_confirm_job:{job.pk}",
        )
        words = {**_words(job), "real": _hm(real_minutes), "hours": hours}
        if job.extra_minutes:
            text = _(
                "%(unit)s says the %(item)s took %(real)s hours, more than the %(time)s agreed. Please accept the "
                "extra time or pay only the hours agreed. Without an answer within %(hours)s hours, the hours "
                "agreed are paid."
            )
        else:
            text = _(
                "%(unit)s says the %(item)s is done: %(real)s hours. Please confirm that it took place. Without an "
                "answer within %(hours)s hours, it counts as confirmed."
            )
        _tell_customer(job, text % words)
        return job


def confirm_job(job, customer, accept_extra=False, actor_ref=None) -> Job:
    """The customer confirms: the real hours are charged (the extra only if accepted) and the provider is paid."""
    _need_pay_rule()
    with transaction.atomic():
        job = _lock(job)
        if customer is not None and job.customer_id != customer.pk:
            raise MarketError(_("This is not your job."))
        if job.status not in ("done", "disputed"):
            raise MarketError(_("This job has not been reported as done yet."))
        paid = job.real_minutes if (job.real_minutes <= job.minutes or accept_extra) else job.minutes
        charge = price_for(job, paid)
        if job.hold_id:
            try:
                ledger.capture_hold(
                    job.hold,
                    _("Job: %(time)s of %(item)s with %(unit)s") % {**_words(job), "time": _hm(paid)},
                    amount=charge,
                )
            except ledger.LedgerError:
                raise MarketError(
                    _("Not enough UNIQ available for the extra time. You can pay the hours agreed instead.")
                ) from None
        job.paid_minutes, job.charged_uniq = paid, charge
        job.status, job.confirmed_at = "confirmed", timezone.now()
        job.hours_entry = _provider_hours(job, paid)
        job.save(update_fields=["paid_minutes", "charged_uniq", "status", "confirmed_at", "hours_entry"])
        audit.record(actor_ref or customer.number, "job.confirmed", job, paid=paid, charge=str(charge))
        unit_services.touch(job.offer.unit)
        _tell_unit(job, _("The customer confirmed the %(item)s: %(paid)s hours.") % {**_words(job), "paid": _hm(paid)})
        return job


def _provider_hours(job, paid_minutes):
    """The provider's hours: the hours paid and the travel, created as service hours and approved as for bookings."""
    minutes = min(paid_minutes + job.travel_minutes, 24 * 60)
    day = min(job.starts_at.astimezone(BERLIN).date(), today())
    kwargs = {"activity": "booking", "ref_type": "job", "ref_id": job.pk, "note": job.offer.item.name}
    try:
        return unit_services.record_hours(job.provider, job.offer.unit, day, minutes, **kwargs)
    except unit_services.UnitError:
        # that month is closed: the hours count from today
        return unit_services.record_hours(job.provider, job.offer.unit, today(), minutes, **kwargs)


def auto_confirm_jobs(now=None) -> int:
    """Jobs reported done with no answer in time count as confirmed, without any extra time."""
    cutoff = (now or timezone.now()) - timedelta(hours=get_param("economy.services.customer_confirm_hours"))
    count = 0
    for job in Job.objects.filter(status="done", done_at__lte=cutoff):
        confirm_job(job, None, accept_extra=False, actor_ref="system")
        count += 1
    return count


def dispute_job(job, customer, text="") -> Job:
    """The customer says it did not take place as it should. The UNIQ stay held; members look at it."""
    with transaction.atomic():
        job = _lock(job)
        if job.customer_id != customer.pk:
            raise MarketError(_("This is not your job."))
        if job.status != "done":
            raise MarketError(_("There is nothing to report about this job now."))
        job.status, job.dispute_text = "disputed", (text or "").strip()[:300]
        job.save(update_fields=["status", "dispute_text"])
        audit.record(customer.number, "job.disputed", job)
        from apps.tickets import briefs

        briefs.dispute(customer, _("Not performed"), job.offer.item.name, job.offer.unit, {"job": job.pk, "text": text})
        return job


def no_show_job(job, provider) -> Job:
    """The customer was not there. Nothing is charged; the held UNIQ are released."""
    with transaction.atomic():
        job = _lock(job)
        _need_worker(provider, job.offer.unit)
        if job.status != "booked" or job.starts_at > timezone.now():
            raise MarketError(_("This job cannot be marked like this."))
        job.status = "no_show"
        job.save(update_fields=["status"])
        _release(job, _("The customer was not there"))
        audit.record(provider.number, "job.no_show", job)
        if get_param("economy.services.no_show_paid"):
            job.provider = job.provider or provider
            job.hours_entry = _provider_hours(job, job.minutes)
            job.save(update_fields=["provider", "hours_entry"])
        give_back_service_inputs(job=job)
        return job


def release_jobs(unit) -> int:
    """A unit was paused: jobs that have not started are cancelled, their UNIQ released and the customers told."""
    count = 0
    with transaction.atomic():
        for job in Job.objects.filter(offer__unit=unit, status__in=["asked", "proposed", "booked"]):
            job = _lock(job)
            if job.status not in ("asked", "proposed", "booked"):
                continue
            if job.status == "booked" and job.starts_at <= timezone.now():
                continue  # it has started: it is finished and paid as agreed
            job.status = "cancelled"
            job.save(update_fields=["status"])
            _release(job, _("The unit was paused"))
            give_back_service_inputs(job=job)
            audit.record("system", "job.released", job, unit=unit.pk)
            _tell_customer(
                job,
                _(
                    "Your %(item)s with %(unit)s was cancelled: the unit was paused while members review it. Your UNIQ "
                    "are free again."
                )
                % _words(job),
            )
            count += 1
    return count


if release_jobs not in unit_services.PAUSE_HOOKS:
    unit_services.PAUSE_HOOKS.append(release_jobs)


def close_check(unit) -> list:
    """Jobs that are still asked for or agreed stop a unit from closing."""
    n = Job.objects.filter(offer__unit=unit, status__in=["asked", "proposed", "booked"]).count()
    if not n:
        return []
    text = ngettext(
        "%(n)s job is still asked for or agreed. Finish or cancel it first.",
        "%(n)s jobs are still asked for or agreed. Finish or cancel them first.",
        n,
    )
    return [text % {"n": n}]


if close_check not in unit_services.CLOSE_CHECKS:
    unit_services.CLOSE_CHECKS.append(close_check)


def customer_actions(job) -> set:
    now = timezone.now()
    actions = set()
    if job.status in ("asked", "proposed") or (job.status == "booked" and job.starts_at and job.starts_at > now):
        actions.add("cancel")
    if job.status == "proposed":
        actions.update({"accept_proposal", "decline_proposal"})
    if job.status in ("done", "disputed"):
        actions.add("confirm")
        if job.extra_minutes:
            actions.add("accept_extra")
    if job.status == "done":
        actions.add("dispute")
    if job.status == "confirmed" and not hasattr(job, "review"):
        actions.add("review")
    return actions


def provider_actions(job) -> set:
    now = timezone.now()
    actions = set()
    if job.status == "asked":
        actions.update({"accept", "propose", "decline"})
    if job.status == "booked" and job.starts_at:
        if job.starts_at > now:
            actions.add("cancel")
        else:
            actions.update({"done", "no_show"})
    return actions


def catalogue_price(offer, minutes) -> Decimal:
    """What `minutes` of this offer would cost if asked for now (shown on the offer page)."""
    return Decimal(0) if offer.unit.kind == "social" else catalogue.job_price(offer, minutes)
