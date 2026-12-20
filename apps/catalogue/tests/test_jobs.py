"""Services by the hour (owner, 2026-12-20, P15.T22): a job costs its hours times the value of an hour, plus what
it needs once per job (travel at the customer's place, once-per-job inputs)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.catalogue import services
from apps.catalogue.models import Item, Offer
from apps.market import services as market
from apps.units import services as units
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal


def job_offer(member, unit, name="Cleaning a flat", **kw):
    item = services.create_item(name, "service", "h")
    fields = {
        "booking_mode": "ask",
        "job_min_minutes": 120,
        "job_max_minutes": 240,
        "duration_minutes": 60,
        "capacity": 1,
        "place": "customer",
        "travel_minutes": 30,
    }
    fields.update(kw)
    return services.create_offer(member, unit, item, **fields)


def test_the_price_of_a_job_with_hourly_and_once_per_job_inputs():
    me, other = make_member(), make_member("b@x.org", "Bo")
    unit = units.open_unit(me, {"name": "Clean Team", "kind": "service"})
    shop = units.open_unit(other, {"name": "Soap Works", "kind": "production"})
    soap = services.create_item("Cleaner, 1 bottle", "product", "pc")
    made = services.create_offer(other, shop, soap, batch_size=D(10), direct_minutes_per_batch=60)
    services.publish_offer(made, other)

    offer = job_offer(me, unit)
    assert offer.is_job and offer.declared_hours_per_unit == D("1.0000")  # travel is not paid for each hour
    services.add_input(me, offer, "Cloth", "pc", D(1), "buy_outside", euro_price_estimate=D("0.50"))
    services.add_input(me, offer, "Cleaner, 1 bottle", "pc", D(1), "unicorn", per_job=True)
    services.add_input(me, offer, "Bin bags", "pc", D(2), "buy_outside", euro_price_estimate=D("0.50"), per_job=True)
    services.publish_offer(offer, me)
    services.recompute_values()
    offer.refresh_from_db()

    assert offer.value_direct == D("1.0000") and offer.value_total == D("1.0000")  # an hour of work
    assert offer.euro_content == D("0.5000")  # the cloth, for each hour
    assert offer.value_per_job == D("0.6000")  # 30 minutes of travel + the bottle's 0.1 hours
    assert offer.euro_per_job == D("1.0000")  # the bin bags: euros, never hours
    assert services.job_price(offer, 180) == D("3.6000")  # 3 hours × 1.00 + 0.60
    preview = services.preview(offer)
    assert (preview.per_job, preview.euro_per_job) == (D("0.6000"), D("1.0000"))


def test_travel_counts_only_at_the_customers_place():
    me = make_member()
    unit = units.open_unit(me, {"name": "Tutors", "kind": "service"})
    offer = job_offer(me, unit, "Maths lessons", place="unit", travel_minutes=45)
    services.publish_offer(offer, me)
    services.recompute_values()
    offer.refresh_from_db()
    assert offer.value_per_job == 0 and services.job_price(offer, 90) == D("1.5000")


def test_the_hours_of_a_job_are_checked():
    me = make_member()
    unit = units.open_unit(me, {"name": "Clean Team", "kind": "service"})
    with pytest.raises(services.CatalogueError):
        job_offer(me, unit, job_min_minutes=240, job_max_minutes=120)
    with pytest.raises(services.CatalogueError):
        job_offer(me, unit, "Gardening", duration_minutes=90)  # a job is counted per hour
    item = Item.objects.create(name="A class", kind="service", uom_id="service")
    session = Offer(unit=unit, item=item, duration_minutes=60, capacity=10, job_min_minutes=60)
    with pytest.raises(ValidationError):
        session.full_clean(exclude=["unit", "item"])


def test_only_a_job_has_inputs_needed_once_per_job():
    me = make_member()
    unit = units.open_unit(me, {"name": "Hair", "kind": "service"})
    item = services.create_item("Haircut", "service", "service")
    offer = services.create_offer(me, unit, item, duration_minutes=40, capacity=1)
    with pytest.raises(services.CatalogueError):
        services.add_input(me, offer, "Shampoo", "ml", D(15), "buy_outside", euro_price_estimate=D(1), per_job=True)


def test_a_job_has_no_sessions():
    me = make_member()
    unit = units.open_unit(me, {"name": "Clean Team", "kind": "service"})
    offer = job_offer(me, unit)
    services.publish_offer(offer, me)
    with pytest.raises(market.MarketError):
        market.create_slot(me, offer, timezone.now() + timedelta(days=1))


def test_adding_a_job_from_the_unit_page(client):
    me = make_member()
    unit = units.open_unit(me, {"name": "Byte Help", "kind": "service"})
    client.force_login(me.user)
    r = client.post(
        reverse("catalogue:offer_start", args=[unit.slug]),
        {"name": "Computer help at home", "kind": "service", "booking": "free_time"},
    )
    item = Item.objects.get(name="Computer help at home")
    assert item.uom_id == "h" and r["Location"].endswith(f"?item={item.pk}&mode=free_time")
    page = client.get(r["Location"]).content.decode()
    assert "How many hours does a job take?" in page
    r = client.post(
        r["Location"],
        {"item": item.pk, "booking_mode": "free_time", "min_hours": "1", "max_hours": "3.5", "place": "customer",
         "travel_minutes": "20"},
    )  # fmt: skip
    offer = Offer.objects.get(item=item)
    assert (offer.booking_mode, offer.job_min_minutes, offer.job_max_minutes) == ("free_time", 60, 210)
    assert (offer.duration_minutes, offer.capacity, offer.travel_minutes) == (60, 1, 20)
    page = client.get(reverse("catalogue:recipe", args=[offer.pk])).content.decode()
    assert "once per job" in page
    services.publish_offer(offer, me)
    services.recompute_values()
    page = client.get(reverse("catalogue:offer", args=[offer.pk])).content.decode()
    assert "UNIQ an hour" in page and "A job takes 1 to 3.5 hours" in page
