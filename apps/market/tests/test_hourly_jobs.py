"""Jobs by the hour (owner, 2026-12-20, P15.T23): asked, accepted or proposed, done with the real hours, confirmed."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.catalogue import services as cat
from apps.core.words import hm
from apps.ledger import services as ledger
from apps.ledger.models import Account, Hold, Transaction
from apps.market import hourly
from apps.market.models import Job
from apps.market.services import MarketError
from apps.units.models import HoursEntry

from .conftest import fund, make_member, unit_for

pytestmark = pytest.mark.django_db
D = Decimal


class Cleaning:
    """Cleaning a flat: 2 to 4 hours, at the customer's place, 30 minutes of travel, a bottle once per job."""

    def __init__(self, kind="service"):
        self.provider = make_member("clean@x.org", "Cleaner")
        self.unit = unit_for(self.provider, "clean", kind=kind)
        item = cat.create_item("Cleaning a flat", "service", "h")
        self.offer = cat.create_offer(
            self.provider,
            self.unit,
            item,
            booking_mode="ask",
            job_min_minutes=120,
            job_max_minutes=240,
            duration_minutes=60,
            capacity=1,
            place="customer",
            travel_minutes=30,
        )
        cat.add_input(self.provider, self.offer, "Bin bags", "pc", D(2), "buy_outside", euro_price_estimate=D("0.5"))
        cat.publish_offer(self.offer, self.provider)
        cat.recompute_values()
        self.offer.refresh_from_db()

    def customer(self, uniq=10, email="cust@x.org"):
        m = make_member(email, "Customer")
        if uniq:
            fund(m, uniq)
        return m


def start_in(hours=24):
    return (timezone.now() + timedelta(hours=hours)).replace(second=0, microsecond=0)


def available(member):
    return ledger.available(ledger.member_account(member))


def test_hf05_job_moves_no_uniq_between_members_and_pays_the_real_hours():
    w = Cleaning()
    c = w.customer()
    assert w.offer.value_total == D("1.0000") and w.offer.value_per_job == D("0.5000")  # 30 min of travel
    job = hourly.ask_job(c, w.offer, 180, note="three rooms")
    assert job.price_uniq == D("3.5000") and job.hold.amount == D("3.5000") and job.status == "asked"
    assert available(c) == D("6.5000")
    hourly.accept_job(job, w.provider, start_in())
    job.refresh_from_db()
    assert job.status == "booked" and job.provider == w.provider
    with pytest.raises(MarketError):
        hourly.report_done(job, w.provider, 150)  # not started yet
    with freeze_time(timezone.now() + timedelta(days=2)):
        hourly.report_done(job, w.provider, 150)  # fewer hours than agreed
        hourly.confirm_job(job, c)
    job.refresh_from_db()
    assert (job.status, job.paid_minutes, job.charged_uniq) == ("confirmed", 150, D("3.0000"))
    assert job.hold.status == Hold.CAPTURED and available(c) == D("7.0000")  # the rest was released
    purchase = Transaction.objects.get(kind="purchase")
    kinds = {e.account.kind for e in purchase.entries.all()}
    assert kinds == {Account.MEMBER, Account.FUND1}  # the customer pays Fund 1, never the provider
    entry = HoursEntry.objects.get(ref_type="job", ref_id=str(job.pk))
    assert entry.member == w.provider and entry.minutes == 180 and entry.status == "paid"  # 150 + 30 of travel


def test_extra_hours_are_charged_only_when_the_customer_accepts():
    w = Cleaning()
    c = w.customer()
    job = hourly.ask_job(c, w.offer, 120)
    hourly.accept_job(job, w.provider, start_in())
    with freeze_time(timezone.now() + timedelta(days=2)):
        hourly.report_done(job, w.provider, 180)
        job.refresh_from_db()
        assert job.extra_minutes == 60 and "accept_extra" in hourly.customer_actions(job)
        hourly.confirm_job(job, c, accept_extra=True)
    job.refresh_from_db()
    assert job.paid_minutes == 180 and job.charged_uniq == D("3.5000")

    second = hourly.ask_job(c, w.offer, 120)
    hourly.accept_job(second, w.provider, start_in())
    with freeze_time(timezone.now() + timedelta(days=2)):
        hourly.report_done(second, w.provider, 200)
        hourly.confirm_job(second, c)  # pays only the hours agreed
    second.refresh_from_db()
    assert second.paid_minutes == 120 and second.charged_uniq == D("2.5000")


def test_silence_pays_the_agreed_hours_without_the_extra():
    w = Cleaning()
    c = w.customer()
    job = hourly.ask_job(c, w.offer, 120)
    hourly.accept_job(job, w.provider, start_in())
    later = timezone.now() + timedelta(days=2)
    with freeze_time(later):
        hourly.report_done(job, w.provider, 240)
    assert hourly.auto_confirm_jobs(later + timedelta(hours=1)) == 0  # not yet
    assert hourly.auto_confirm_jobs(later + timedelta(hours=49)) == 1
    job.refresh_from_db()
    assert job.status == "confirmed" and job.paid_minutes == 120


def test_a_proposal_changes_the_hold_and_can_be_declined():
    w = Cleaning()
    c = w.customer()
    job = hourly.ask_job(c, w.offer, 120)
    with pytest.raises(MarketError):
        hourly.propose_job(job, w.provider, start_in(), 300)  # beyond the most hours of a job
    hourly.propose_job(job, w.provider, start_in(48), 240, "the flat is big")
    hourly.answer_proposal(job, c, True)
    job.refresh_from_db()
    assert (job.status, job.minutes, job.price_uniq, job.hold.amount) == ("booked", 240, D("4.5000"), D("4.5000"))
    assert Hold.objects.filter(status=Hold.RELEASED).count() == 1

    other = hourly.ask_job(c, w.offer, 120)
    hourly.propose_job(other, w.provider, start_in(72))
    hourly.answer_proposal(other, c, False)
    other.refresh_from_db()
    assert other.status == "cancelled" and other.hold.status == Hold.RELEASED


def test_cancel_decline_and_no_show_release_the_hold():
    w = Cleaning()
    c = w.customer()
    asked = hourly.ask_job(c, w.offer, 120)
    hourly.decline_job(asked, w.provider, "fully booked")
    asked.refresh_from_db()
    assert asked.status == "declined" and asked.hold.status == Hold.RELEASED
    booked = hourly.ask_job(c, w.offer, 120)
    hourly.accept_job(booked, w.provider, start_in())
    hourly.cancel_job(booked, c)
    booked.refresh_from_db()
    assert booked.status == "cancelled" and booked.hold.status == Hold.RELEASED
    missed = hourly.ask_job(c, w.offer, 120)
    hourly.accept_job(missed, w.provider, start_in())
    with freeze_time(timezone.now() + timedelta(days=2)):
        with pytest.raises(MarketError):
            hourly.cancel_job(missed, c)  # too late
        hourly.no_show_job(missed, w.provider)
    missed.refresh_from_db()
    assert missed.status == "no_show" and missed.hold.status == Hold.RELEASED
    assert available(c) == D("10.0000")


def test_the_rules_of_asking():
    w = Cleaning()
    c = w.customer(uniq=1)
    with pytest.raises(MarketError, match="between 2.h and 4.h"):
        hourly.ask_job(c, w.offer, 60)
    with pytest.raises(MarketError, match="not have enough UNIQ"):
        hourly.ask_job(c, w.offer, 120)
    with pytest.raises(MarketError):
        hourly.ask_job(w.provider, w.offer, 120)  # not one's own unit


def test_a_social_job_holds_nothing_and_still_pays_the_provider():
    w = Cleaning(kind="social")
    c = w.customer(uniq=0)
    job = hourly.ask_job(c, w.offer, 120)
    assert job.free and job.hold is None and job.price_uniq == 0
    hourly.accept_job(job, w.provider, start_in())
    with freeze_time(timezone.now() + timedelta(days=2)):
        hourly.report_done(job, w.provider, 120)
        hourly.confirm_job(job, c)
    job.refresh_from_db()
    assert job.charged_uniq == 0 and HoursEntry.objects.get(ref_type="job").status == "paid"


def test_the_pages_of_a_job(client):
    w = Cleaning()
    c = w.customer()
    client.force_login(c.user)
    page = client.get(reverse("catalogue:offer", args=[w.offer.pk])).content.decode()
    assert "Ask for it" in page and hm(120) in page and hm(240) in page
    r = client.post(
        reverse("market:ask_job", args=[w.offer.pk]),
        {"time_h": "2", "time_m": "30", "wished_time": "morning", "note": "the kitchen too"},
    )
    assert r.status_code == 302
    job = Job.objects.get()
    assert job.minutes == 150 and job.wished_time == "morning"
    assert "Cleaning a flat" in client.get(reverse("market:my_orders")).content.decode()
    assert client.post(reverse("market:job_action", args=[job.pk, "accept"])).status_code == 404  # not a worker

    client.force_login(w.provider.user)
    page = client.get(reverse("market:work", args=[w.unit.slug])).content.decode()
    assert "the kitchen too" in page and reverse("market:job_action", args=[job.pk, "accept"]) in page
    start = start_in().astimezone(hourly.BERLIN)
    client.post(reverse("market:job_action", args=[job.pk, "accept"]), {"starts_at": f"{start:%Y-%m-%d %H:%M}"})
    job.refresh_from_db()
    assert job.status == "booked"
    with freeze_time(timezone.now() + timedelta(days=2)):
        client.logout()  # a session idle for two days has ended: sign in again
        client.force_login(w.provider.user)
        client.post(reverse("market:job_action", args=[job.pk, "done"]), {"hours": "2.5"})
        client.logout()
        client.force_login(c.user)
        client.post(reverse("market:job_action", args=[job.pk, "confirm"]))
    job.refresh_from_db()
    assert job.status == "confirmed"
    r = client.post(reverse("market:review_job", args=[job.pk]), {"stars": "5", "text": "Spotless"})
    assert r.status_code == 302 and job.review.stars == 5


# --- A unit is paused or closed (found while working on P15.T29) ---


def test_a_paused_unit_releases_its_jobs_and_tells_the_customers():
    from apps.tickets.models import Notification
    from apps.units import services as units

    w = Cleaning()
    c = w.customer(30)
    asked = hourly.ask_job(c, w.offer, 120)
    agreed = hourly.accept_job(hourly.ask_job(c, w.offer, 120), w.provider, start_in(48))
    running = hourly.accept_job(hourly.ask_job(c, w.offer, 120), w.provider, start_in(24))
    Job.objects.filter(pk=running.pk).update(starts_at=timezone.now() - timedelta(hours=1))
    units.pause_unit(w.unit, "a panel looked at it")
    for job in (asked, agreed, running):
        job.refresh_from_db()
    assert (asked.status, agreed.status, running.status) == ("cancelled", "cancelled", "booked")
    assert available(c) == D("27.5000")  # only the job that has started is still held
    assert not agreed.input_requests.exclude(status="cancelled").exists()
    assert Notification.objects.filter(member=c, text__contains="was cancelled").count() == 2


def test_agreed_jobs_stop_a_unit_from_closing():
    from apps.units import services as units

    w = Cleaning()
    job = hourly.ask_job(w.customer(), w.offer, 120)
    [reason] = units.close_unit(w.unit, "moving away", member=w.provider)
    assert "asked for 1 job" in reason
    hourly.decline_job(job, w.provider)
    assert units.close_unit(w.unit, "moving away", member=w.provider) == []
