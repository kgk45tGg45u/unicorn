"""Things in use: asked for with the first work that needs them, counted, finished, corrected (owner, 2026-12-25,
P15.T29)."""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.catalogue import services as cat
from apps.market import hourly, supplies
from apps.market import services as market
from apps.market.models import InputRequest, ProductionOrder, PurchaseNeed, RunningSupply
from apps.tickets.models import Notification
from apps.units import services as us

from .conftest import ServiceWorld, fund, make_member, unit_for

pytestmark = pytest.mark.django_db
D = Decimal


def next_year(month, day=10, hour=10):
    """A moment in the coming year: far enough ahead for every job, and always the same month."""
    return datetime(market.today().year + 1, month, day, hour, tzinfo=market.BERLIN)


class Cleaner:
    """Cleaning by the hour, 1 to 4 hours. The needed things are added by each test."""

    def __init__(self, **thing):
        self.me = make_member("clean@x.org", "Cleaner")
        self.unit = unit_for(self.me, "clean", kind="service")
        self.offer = self.new_offer("Cleaning a flat")
        if thing:
            self.need(self.offer, **thing)
        self.publish(self.offer)
        self.customer = make_member("cust@x.org", "Customer")
        fund(self.customer, 200)

    def new_offer(self, name):
        return cat.create_offer(
            self.me, self.unit, cat.create_item(name, "service", "h"),
            booking_mode="ask", job_min_minutes=60, job_max_minutes=240, duration_minutes=60, capacity=1,
        )  # fmt: skip

    def need(self, offer, name="Brush", euros=10, rhythm="lasting", lasts_for=20, **kw):
        kw.setdefault("per_job", True)
        return cat.add_input(
            self.me, offer, name, "pc", 1, "buy_outside",
            euro_price_estimate=D(euros), rhythm=rhythm, lasts_for=lasts_for, **kw,
        )  # fmt: skip

    def publish(self, offer):
        cat.publish_offer(offer, self.me)
        cat.recompute_values()
        offer.refresh_from_db()

    def job(self, start, minutes=60, offer=None):
        job = hourly.ask_job(self.customer, offer or self.offer, minutes)
        return hourly.accept_job(job, self.me, start)

    def do(self, job, minutes=60):
        with freeze_time(job.starts_at + timedelta(hours=5)):
            hourly.report_done(job, self.me, minutes)


def in_use():
    return RunningSupply.objects.filter(status="in_use")


def arrives():
    """The trade fund's purchases are bought and delivered."""
    PurchaseNeed.objects.update(status="covered")


def test_the_first_job_asks_for_it_and_the_second_does_not():
    w = Cleaner()
    row = w.need(w.offer)
    job = w.job(next_year(1))
    thing = RunningSupply.objects.get()
    request = InputRequest.objects.get()
    assert request.supply == thing and request.job is None and request.consumer_unit == w.unit
    assert thing.offer == w.offer and thing.quantity == 1 and thing.ends_on is None
    assert PurchaseNeed.objects.get().euro_estimate == D("10.00")
    w.job(next_year(4))
    assert InputRequest.objects.count() == 1 and RunningSupply.objects.count() == 1
    w.do(job)
    thing.refresh_from_db()
    assert thing.used_share == D("0.05")  # one of about 20 jobs
    assert supplies.in_use(w.unit)[0].done == D("1.0")
    row.refresh_from_db()
    assert row.lasts_for == 20  # nothing is corrected while it is in use


def test_hf03_a_monthly_thing_does_not_move_with_demand():
    w = Cleaner(name="Phone", rhythm="month", lasts_for=10)
    before = (w.offer.value_total, w.offer.value_per_job, w.offer.euro_per_job, w.offer.euro_content)
    assert w.offer.euro_per_job == D("1.0000")  # €10 / 10 jobs a month
    quiet = w.job(next_year(2))
    assert quiet.price_uniq == D("1.0000")
    cat.recompute_values()
    w.offer.refresh_from_db()
    assert (w.offer.value_total, w.offer.value_per_job, w.offer.euro_per_job, w.offer.euro_content) == before
    for hour in range(11, 19):  # a busy month
        w.job(next_year(2, day=11, hour=hour))
    cat.recompute_values()
    w.offer.refresh_from_db()
    assert (w.offer.value_total, w.offer.value_per_job, w.offer.euro_per_job, w.offer.euro_content) == before


def test_finished_asks_for_a_new_one_and_corrects_the_number():
    w = Cleaner()
    row = w.need(w.offer)
    first, second = w.job(next_year(1)), w.job(next_year(1, day=12))
    thing = RunningSupply.objects.get()
    with pytest.raises(market.MarketError, match="not arrived"):
        supplies.finish(w.me, thing)
    arrives()
    w.do(first)
    w.do(second)
    supplies.finish(w.me, thing)
    row.refresh_from_db()
    assert row.lasts_for == D("2.00")  # it lasted for 2 jobs, not 20
    cat.recompute_values()
    w.offer.refresh_from_db()
    assert w.offer.euro_per_job == D("5.0000")
    assert not in_use().exists()  # no job needs a new one yet
    with pytest.raises(market.MarketError, match="already marked"):
        supplies.finish(w.me, thing)
    w.job(next_year(3))
    assert in_use().get() != thing and InputRequest.objects.filter(status="open").count() == 2


def test_finished_with_agreed_work_ahead_asks_at_once_and_broken_corrects_nothing():
    w = Cleaner()
    row = w.need(w.offer)
    done = w.job(next_year(1))
    w.job(next_year(2))  # agreed, still to do
    arrives()
    w.do(done)
    thing = in_use().get()
    supplies.finish(w.me, thing, broke=True)
    row.refresh_from_db()
    thing.refresh_from_db()
    assert row.lasts_for == 20 and thing.broke and thing.status == "finished"
    new = in_use().get()
    assert new != thing and new.requests.get().status == "open"


def test_two_offers_share_one_monthly_thing_and_each_month_has_its_own():
    w = Cleaner(name="Phone", rhythm="month", lasts_for=10)
    windows = w.new_offer("Cleaning windows")
    w.need(windows, name="Phone", rhythm="month", lasts_for=10)
    w.publish(windows)
    a, b = w.job(next_year(1)), w.job(next_year(1, day=20), offer=windows)
    thing = RunningSupply.objects.get()
    assert (thing.starts_on.day, thing.ends_on.day) == (1, 31)
    w.do(a)
    w.do(b)
    thing.refresh_from_db()
    assert thing.used_share == D("0.2")
    w.job(next_year(2), offer=windows)
    assert [s.starts_on.month for s in in_use()] == [1, 2] and InputRequest.objects.count() == 2


def test_a_yearly_thing_lasts_twelve_months_from_the_first_work():
    w = Cleaner(name="Insurance", rhythm="year", lasts_for=50)
    w.job(next_year(5, day=20))
    thing = in_use().get()
    year = market.today().year + 1
    assert (thing.starts_on, thing.ends_on) == (date(year, 5, 1), date(year + 1, 4, 30))
    w.job(next_year(12))
    assert in_use().count() == 1
    w.job(next_year(3))  # an earlier job: the year now starts in March and covers the other two as well
    assert in_use().get().starts_on == date(year, 3, 1)
    thing.refresh_from_db()
    assert thing.status == "cancelled" and thing.requests.get().status == "cancelled"
    assert sum(n.quantity for n in PurchaseNeed.objects.all()) == 1


def test_cancelling_the_only_job_cancels_the_request():
    w = Cleaner()
    w.need(w.offer)
    first, second = w.job(next_year(1)), w.job(next_year(2))
    hourly.cancel_job(first, w.customer)
    assert in_use().count() == 1  # the second job still needs it
    hourly.cancel_job(second, w.me)
    assert not in_use().exists() and InputRequest.objects.get().status == "cancelled"
    assert PurchaseNeed.objects.get().quantity == 0
    third = w.job(next_year(3))
    PurchaseNeed.objects.update(status="requested")  # the trade fund is already buying it
    hourly.cancel_job(third, w.customer)
    assert in_use().count() == 1  # it is on its way: kept for the next job


def test_a_session_and_a_batch_ask_and_count():
    salon = ServiceWorld()
    cat.add_input(
        salon.provider, salon.offer, "Scissors sharpening", "pc", 1, "buy_outside",
        euro_price_estimate=D(12), rhythm="month", lasts_for=40,
    )  # fmt: skip
    slot = salon.slot()
    booking = market.book(salon.customer(), slot)
    thing = RunningSupply.objects.get()
    assert thing.rhythm == "month"
    market.cancel_booking(booking, booking.customer)
    thing.refresh_from_db()
    assert thing.status == "cancelled"
    market.book(salon.customer("d@x.org"), slot)
    with freeze_time(slot.starts_at + timedelta(hours=2)):
        market.mark_performed(slot, salon.provider)
    assert in_use().get().used_share == D("0.025")


def test_a_batch_uses_a_thing_that_another_unit_makes(world):
    w = world
    carpenter = make_member("wood@x.org", "Wood")
    wood = unit_for(carpenter, "wood", kind="production")
    board = cat.create_item("Bread board", "product", "pc")
    offer = cat.create_offer(carpenter, wood, board, batch_size=D(1), direct_minutes_per_batch=120, cycle_days=2)
    cat.publish_offer(offer, carpenter)
    cat.add_input(w.baker, w.bread, "Bread board", "pc", 1, "unicorn", rhythm="lasting", lasts_for=50)
    cat.recompute_values()
    w.bread.refresh_from_db()
    assert w.bread.value_total == D("0.1435")  # 0.1425 + 2 hours / 50 batches / 40 loaves
    line = market.place_order(w.buyer(uniq=30), w.bread, 40)
    market.place_order(w.buyer("b2@x.org", uniq=30), w.bread, 80)
    thing = RunningSupply.objects.get()
    request = thing.requests.get()
    assert request.supplier_offer == offer and ProductionOrder.objects.filter(offer=offer).count() == 1
    line.refresh_from_db()
    po = line.production_order
    market.start_production(po, w.baker)
    market.complete_production(po, w.baker, po.quantity)
    thing.refresh_from_db()
    assert thing.used_share == (po.quantity / 40 / 50).quantize(D("0.000001"))


def test_after_two_months_far_from_the_estimate_the_contact_person_is_told():
    w = Cleaner()
    row = w.need(w.offer, name="Phone", rhythm="month", lasts_for=10)
    year = market.today().year + 1
    for month, jobs in ((1, 4), (2, 6)):
        w.job(next_year(month))
        arrives()
        supplies.count_use(w.offer, date(year, month, 12), job=jobs)
    assert supplies.close_ended(date(year, 2, 3)) == 0  # late reports still count
    assert supplies.close_ended(date(year, 2, 20)) == 1
    assert not Notification.objects.filter(text__contains="Phone").exists()
    assert supplies.close_ended(date(year, 3, 20)) == 1
    told = Notification.objects.get(text__contains="Phone")
    assert told.member == w.me and "less work" in told.text
    [question] = supplies.questions(w.unit)
    assert question.real_words == "5 jobs" and question.expected_words == "10 jobs"

    stranger = make_member("s@x.org", "Sam")
    with pytest.raises(market.MarketError):
        supplies.answer_real(stranger, question, take=True)
    supplies.answer_real(w.me, question, take=True)
    row.refresh_from_db()
    assert row.lasts_for == D("5.00") and supplies.questions(w.unit) == []
    with pytest.raises(market.MarketError, match="already answered"):
        supplies.answer_real(w.me, question, take=False)


def test_months_near_the_estimate_or_on_both_sides_of_it_tell_nobody():
    w = Cleaner()
    w.need(w.offer, name="Phone", rhythm="month", lasts_for=10)
    year = market.today().year + 1
    for month, jobs in ((1, 8), (2, 12), (3, 20), (4, 3), (5, 11)):
        w.job(next_year(month))
        arrives()
        supplies.count_use(w.offer, date(year, month, 12), job=jobs)
    supplies.close_ended(date(year, 6, 20))
    assert supplies.questions(w.unit) == [] and not in_use().exists()
    assert not Notification.objects.filter(text__contains="Phone").exists()


def test_an_order_does_not_wait_for_a_thing_that_is_already_there():
    w = Cleaner()
    w.need(w.offer)
    outside = cat.get_param("market.outside_input_days")
    assert cat.lead_time_days(w.offer) == outside
    w.job(next_year(1))
    assert cat.lead_time_days(w.offer) == outside  # asked for, not here yet
    arrives()
    assert cat.lead_time_days(w.offer) == 0


def test_a_thing_whose_recipe_row_was_removed_is_given_back_by_the_daily_work():
    w = Cleaner()
    row = w.need(w.offer)
    w.job(next_year(1))
    cat.remove_input(w.me, row)
    supplies.close_ended()
    assert not in_use().exists() and PurchaseNeed.objects.get().quantity == 0


def test_the_work_page_shows_things_in_use_and_only_workers_answer(client):
    w = Cleaner()
    row = w.need(w.offer)
    job = w.job(next_year(1))
    client.force_login(w.me.user)
    work = reverse("market:work", args=["clean"])
    page = client.get(work).content.decode()
    assert "Things in use" in page and "asked for, not here yet" in page and "Used for 0 of about 20 jobs." in page
    arrives()
    w.do(job)
    thing = in_use().get()
    page = client.get(work).content.decode()
    assert "asked for, not here yet" not in page and "Used for 1 of about 20 jobs." in page
    finished = reverse("market:work_action", args=["clean", "thing_finished"])
    client.force_login(w.customer.user)
    assert client.post(finished, {"id": thing.pk}).status_code == 403
    client.force_login(w.me.user)
    page = client.post(finished, {"id": thing.pk}, follow=True).content.decode()
    assert "This one lasted for 1 job" in page
    row.refresh_from_db()
    assert row.lasts_for == 1
    other = unit_for(make_member("o@x.org", "Olga"), "other", kind="service")
    assert us.is_worker(w.me, other) is False
    wrong = reverse("market:work_action", args=["clean", "thing_sold"])
    assert client.post(wrong, {"id": thing.pk}).status_code == 404


def test_the_real_number_is_taken_with_one_press(client):
    w = Cleaner()
    row = w.need(w.offer, name="Insurance", rhythm="year", lasts_for=100)
    w.job(next_year(1))
    arrives()
    year = market.today().year + 1
    supplies.count_use(w.offer, date(year, 3, 1), job=150)
    supplies.close_ended(date(year + 1, 2, 1))
    client.force_login(w.me.user)
    page = client.get(reverse("market:work", args=["clean"])).content.decode()
    assert "you really did about 150 jobs in this year with it" in page and "Count with 150 jobs" in page
    thing = RunningSupply.objects.get()
    client.post(reverse("market:work_action", args=["clean", "thing_real"]), {"id": thing.pk})
    row.refresh_from_db()
    assert row.lasts_for == 150
    assert timezone.now() > thing.created_at
