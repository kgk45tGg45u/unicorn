"""A service's inputs are ordered when a job is agreed or a session gets its first booking (P15.T26)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.catalogue import services as cat
from apps.core.templatetags.ui_tags import hm
from apps.market import hourly
from apps.market import services as market
from apps.market.models import InputRequest, PurchaseNeed
from apps.units.models import HoursEntry

from .conftest import ServiceWorld, fund, make_member, unit_for

pytestmark = pytest.mark.django_db
D = Decimal


def published(member, unit, item, **fields):
    offer = cat.create_offer(member, unit, item, **fields)
    cat.publish_offer(offer, member)
    return offer


class WebsiteJob:
    """Setting up a website, 2 to 4 hours: hosting bought outside for each hour (a toy number), a logo of 1 hour from
    a design unit once per job, and a USB stick from a shop once per job."""

    def __init__(self):
        self.it = make_member("it@x.org", "Ida")
        self.designer = make_member("design@x.org", "Dan")
        self.shop_worker = make_member("shop@x.org", "Sol")
        self.unit = unit_for(self.it, "byte-help", kind="service")
        design_unit = unit_for(self.designer, "logos", kind="service")
        shop = unit_for(self.shop_worker, "sticks", kind="production")
        self.logo = published(
            self.designer, design_unit, cat.create_item("Logo design", "service", "h"),
            booking_mode="ask", job_min_minutes=60, job_max_minutes=180, duration_minutes=60, capacity=1,
        )  # fmt: skip
        self.stick = published(
            self.shop_worker, shop, cat.create_item("USB stick", "product", "pc"),
            batch_size=D(10), direct_minutes_per_batch=60,
        )  # fmt: skip
        item = cat.create_item("Setting up a website", "service", "h")
        self.offer = cat.create_offer(
            self.it, self.unit, item,
            booking_mode="ask", job_min_minutes=120, job_max_minutes=240, duration_minutes=60, capacity=1,
        )  # fmt: skip
        cat.add_input(self.it, self.offer, "Web hosting", "pc", D(1), "buy_outside", euro_price_estimate=D(2))
        cat.add_input(self.it, self.offer, "Logo design", "h", D(1), "unicorn", per_job=True)
        cat.add_input(self.it, self.offer, "USB stick", "pc", D(1), "unicorn", per_job=True)
        cat.publish_offer(self.offer, self.it)
        cat.recompute_values()
        self.offer.refresh_from_db()
        self.customer = make_member("c@x.org", "Cem")
        fund(self.customer, 20)

    def agreed_job(self, minutes=180):
        job = hourly.ask_job(self.customer, self.offer, minutes)
        start = (timezone.now() + timedelta(days=10)).replace(second=0, microsecond=0)
        return hourly.accept_job(job, self.it, start)


def test_an_agreed_job_orders_its_inputs():
    w = WebsiteJob()
    job = w.agreed_job(180)
    requests = {r.item.name: r for r in InputRequest.objects.filter(job=job)}
    assert set(requests) == {"Web hosting", "Logo design", "USB stick"}
    assert requests["Web hosting"].quantity == D("3.0000")  # for each of the 3 hours
    need = PurchaseNeed.objects.get(unit=w.unit, item__name="Web hosting")
    assert need.quantity == D("3.0000") and need.euro_estimate == D("6.00")
    stick = requests["USB stick"]
    assert stick.supplier_offer == w.stick and stick.child_production_order is not None  # a batch at the shop
    logo = requests["Logo design"]
    assert logo.supplier_offer == w.logo and logo.for_a_service and logo.quantity == D("1.0000")


def test_the_service_unit_does_its_hours_and_the_unit_receives_them():
    w = WebsiteJob()
    job = w.agreed_job()
    logo = InputRequest.objects.get(job=job, item__name="Logo design")
    with pytest.raises(market.MarketError):
        market.deliver_service_input(logo, w.it, 60)  # only the design unit does it
    market.deliver_service_input(logo, w.designer, 75)
    logo.refresh_from_db()
    assert logo.status == "delivered"
    entry = HoursEntry.objects.get(ref_type="input_request", ref_id=str(logo.pk))
    assert entry.member == w.designer and entry.minutes == 75 and entry.activity == "order" and entry.status == "paid"
    market.mark_received(logo, w.it)
    logo.refresh_from_db()
    assert logo.status == "received"


def test_cancelling_a_job_gives_its_inputs_back():
    w = WebsiteJob()
    job = w.agreed_job()
    hourly.cancel_job(job, w.customer)
    assert not InputRequest.objects.filter(job=job).exclude(status="cancelled").exists()
    assert PurchaseNeed.objects.get(item__name="Web hosting").quantity == 0


def test_a_session_asks_for_its_inputs_once_and_gives_them_back_with_its_last_booking():
    salon = ServiceWorld()  # the haircut needs 15 ml of shampoo bought outside
    slot = salon.slot()
    first = market.book(salon.customer(), slot)
    assert InputRequest.objects.filter(slot=slot).count() == 1
    assert PurchaseNeed.objects.get(item__name="Shampoo").quantity == D("15.0000")
    market.cancel_booking(first, first.customer)
    assert not InputRequest.objects.filter(slot=slot).exclude(status="cancelled").exists()
    market.book(salon.customer("d@x.org"), slot)
    assert InputRequest.objects.filter(slot=slot).exclude(status="cancelled").count() == 1


def test_a_free_input_asks_the_member_who_gives_it():
    salon = ServiceWorld()
    helper = make_member("towels@x.org", "Tia")
    cat.add_input(salon.provider, salon.offer, "Clean towel", "pc", D(1), "own_free", provided_by=helper)
    slot = salon.slot()
    market.book(salon.customer(), slot)
    towel = InputRequest.objects.get(slot=slot, item__name="Clean towel")
    assert towel.provided_by == helper and towel.status == "open"
    market.confirm_input(towel, helper)
    market.mark_received(towel, salon.provider)
    towel.refresh_from_db()
    assert towel.status == "received"


def test_the_work_page_shows_the_work_asked_and_takes_the_hours(client):
    w = WebsiteJob()
    job = w.agreed_job()
    logo = InputRequest.objects.get(job=job, item__name="Logo design")
    client.force_login(w.designer.user)
    page = client.get(reverse("market:work", args=["logos"])).content.decode()
    assert "Logo design for Byte-Help" in page and f"Asked for: {hm(60)}." in page
    hours = {"id": logo.pk, "time_h": "1", "time_m": "30"}
    client.post(reverse("market:work_action", args=["logos", "deliver_service_input"]), hours)
    logo.refresh_from_db()
    assert logo.status == "delivered"
    assert HoursEntry.objects.get(ref_type="input_request", ref_id=str(logo.pk)).minutes == 90
