"""Jobs in free times (P15.T24): the provider marks free times; the customer picks a start and the hours."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.catalogue import services as cat
from apps.core.words import hm
from apps.market import hourly
from apps.market.models import Job
from apps.market.services import BERLIN, MarketError

from .conftest import fund, make_member, unit_for

pytestmark = pytest.mark.django_db
D = Decimal


class Help:
    """Computer help at home, 1 to 3 hours, 30 minutes of travel, booked in the provider's free times."""

    def __init__(self):
        self.provider = make_member("it@x.org", "Ida")
        self.unit = unit_for(self.provider, "byte-help", kind="service")
        item = cat.create_item("Computer help at home", "service", "h")
        self.offer = cat.create_offer(
            self.provider,
            self.unit,
            item,
            booking_mode="free_time",
            job_min_minutes=60,
            job_max_minutes=180,
            duration_minutes=60,
            capacity=1,
            place="customer",
            travel_minutes=30,
        )
        cat.publish_offer(self.offer, self.provider)
        cat.recompute_values()
        self.offer.refresh_from_db()
        day = (timezone.now() + timedelta(days=3)).astimezone(BERLIN).date()
        self.start = datetime.combine(day, datetime.min.time(), tzinfo=BERLIN).replace(hour=9)
        self.free = hourly.add_free_time(self.provider, self.offer, self.start, self.start + timedelta(hours=6))

    def customer(self, email="cust@x.org"):
        m = make_member(email, "Customer")
        fund(m, 20)
        return m


def test_a_start_inside_a_free_time_is_agreed_at_once():
    w = Help()
    c = w.customer()
    job = hourly.pick_free_time(c, w.free, w.start + timedelta(hours=1), 120, note="a slow laptop")
    assert (job.status, job.provider, job.free_time) == ("booked", w.provider, w.free)
    assert job.price_uniq == D("2.5000") and job.hold.amount == D("2.5000")  # 2 hours + 30 minutes of travel
    with freeze_time(job.starts_at + timedelta(hours=3)):
        hourly.report_done(job, w.provider, 120)
        hourly.confirm_job(job, c)
    job.refresh_from_db()
    assert job.status == "confirmed" and job.charged_uniq == D("2.5000")


def test_outside_overlapping_or_too_long_is_refused():
    w = Help()
    c, d = w.customer(), w.customer("d@x.org")
    with pytest.raises(MarketError, match="does not fit"):
        hourly.pick_free_time(c, w.free, w.start - timedelta(hours=1), 60)
    with pytest.raises(MarketError, match="does not fit"):
        hourly.pick_free_time(c, w.free, w.start + timedelta(hours=5), 60)  # 60 + 30 minutes of travel
    hourly.pick_free_time(c, w.free, w.start + timedelta(hours=1), 120)  # 10:00 to 12:30 with the travel
    with pytest.raises(MarketError, match="already booked"):
        hourly.pick_free_time(d, w.free, w.start + timedelta(hours=2), 60)
    assert hourly.pick_free_time(d, w.free, w.start + timedelta(hours=3, minutes=30), 60).status == "booked"
    with pytest.raises(MarketError):
        hourly.pick_free_time(c, w.free, w.start + timedelta(hours=1), 240)  # beyond the most hours of a job


def test_free_times_never_overlap_and_a_booked_one_stays():
    w = Help()
    with pytest.raises(MarketError, match="already entered a free time"):
        hourly.add_free_time(w.provider, w.offer, w.start + timedelta(hours=2), w.start + timedelta(hours=8))
    with pytest.raises(MarketError):
        hourly.add_free_time(w.provider, w.offer, w.start + timedelta(days=1), w.start + timedelta(days=1, minutes=30))
    weekly = hourly.add_weekly_free_times(
        w.provider, w.offer, w.start + timedelta(days=1), w.start + timedelta(days=1, hours=2), 3
    )
    assert len(weekly) == 3 and weekly[2].starts_at.astimezone(BERLIN).hour == 9
    hourly.pick_free_time(w.customer(), w.free, w.start, 60)
    with pytest.raises(MarketError):
        hourly.remove_free_time(w.provider, w.free)
    hourly.remove_free_time(w.provider, weekly[0])
    assert len(hourly.open_free_times(w.offer, days=60)) == 3


def test_asking_is_refused_for_a_free_time_offer_and_the_pages_work(client):
    w = Help()
    c = w.customer()
    with pytest.raises(MarketError):
        hourly.ask_job(c, w.offer, 60)
    client.force_login(c.user)
    page = client.get(reverse("catalogue:offer", args=[w.offer.pk])).content.decode()
    assert reverse("market:pick_time", args=[w.free.pk]) in page
    r = client.post(reverse("market:pick_time", args=[w.free.pk]), {"start": "11:15", "time_h": "1", "time_m": "30"})
    assert r.status_code == 302 and r["Location"] == reverse("market:my_orders")
    job = Job.objects.get()
    assert job.starts_at.astimezone(BERLIN).strftime("%H:%M") == "11:15" and job.minutes == 90
    client.force_login(w.provider.user)
    page = client.get(reverse("market:work", args=[w.unit.slug])).content.decode()
    assert "When I am free" in page and f"taken: 11:15, {hm(90)}" in page
    start = (w.start + timedelta(days=2)).astimezone(BERLIN)
    client.post(
        reverse("market:work_action", args=[w.unit.slug, "free_time_add"]),
        {"offer": w.offer.pk, "day": f"{start:%Y-%m-%d}", "clock": "14:00", "ends": "18:00", "weeks": "2"},
    )
    assert len(hourly.open_free_times(w.offer, days=30)) == 3
