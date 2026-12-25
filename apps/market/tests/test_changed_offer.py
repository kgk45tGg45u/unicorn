"""An offer that is in the market can be changed and taken out again (owner, 2026-12-25, P15.T36)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.catalogue import offering
from apps.catalogue import services as cat
from apps.catalogue.models import Offer
from apps.core.models import AuditEvent, Job
from apps.market import hourly, services
from apps.market.models import OrderLine, ServiceSlot, StandingOrder
from apps.tickets.models import Notification
from apps.units.models import HoursEntry

from .conftest import ServiceWorld, World, fund, make_member, unit_for

pytestmark = pytest.mark.django_db
D = Decimal


def part(offer, name):
    return reverse("catalogue:offer_change_part", args=[offer.pk, name])


def change_page(offer):
    return reverse("catalogue:offer_change", args=[offer.pk])


def take_out(offer):
    return reverse("catalogue:offer_take_out", args=[offer.pk])


class Garden:
    """Ada helps in gardens: jobs of one to four hours, half an hour on the way."""

    def __init__(self):
        self.ada = make_member("ada@x.org", "Ada")
        self.unit = unit_for(self.ada, "garden", kind="service")
        item = cat.create_item("Garden help", "service", "h")
        self.offer = cat.create_offer(
            self.ada,
            self.unit,
            item,
            booking_mode="ask",
            place="customer",
            travel_minutes=30,
            duration_minutes=60,
            capacity=1,
            job_min_minutes=60,
            job_max_minutes=240,
        )
        cat.publish_offer(self.offer, self.ada)
        cat.recompute_values()
        self.offer.refresh_from_db()

    def customer(self):
        bo = make_member("bo@x.org", "Bo")
        fund(bo, 10)
        return bo


@pytest.fixture
def garden():
    return Garden()


def test_hf03_a_changed_offer_keeps_the_price_of_what_is_agreed(garden, client):
    bo = garden.customer()
    job = hourly.ask_job(bo, garden.offer, 120)
    assert job.price_uniq == D("2.5")
    client.force_login(garden.ada.user)
    r = client.post(part(garden.offer, "how"), {"booking": "ask", "place": "customer", "travel_h": "1"}, follow=True)
    assert "What people have ordered keeps its price." in r.content.decode()
    r = client.post(part(garden.offer, "time"), {"least_h": "3", "most_h": "5"}, follow=True)
    assert r.redirect_chain[-1][0] == change_page(garden.offer) and "3 h to 5 h" in r.content.decode().replace(
        "\xa0", " "
    )
    assert Job.objects.filter(kind="catalogue.recompute", status="queued").exists()
    cat.recompute_values()
    garden.offer.refresh_from_db()
    assert garden.offer.value_per_job == D(1) and garden.offer.job_min_minutes == 180

    job.refresh_from_db()
    assert (job.price_uniq, job.travel_minutes, job.hold.amount) == (D("2.5"), 30, D("2.5"))
    job = hourly.accept_job(job, garden.ada, timezone.now() + timedelta(days=1))  # the two hours are still agreed
    assert job.status == "booked"
    with pytest.raises(services.MarketError):
        hourly.ask_job(bo, garden.offer, 120)  # a new one takes three hours or more
    assert hourly.ask_job(bo, garden.offer, 180).price_uniq == D(4)


def test_an_order_keeps_its_price_when_the_recipe_changes(world, client):
    line = services.place_order(world.buyer(), world.bread, D(10))
    before = line.price_uniq
    client.force_login(world.baker.user)
    data = {"go": "40", "work_h": "8", "days": "2", "setup_h": "0", "setup_m": "30"}
    r = client.post(part(world.bread, "time"), data, follow=True)
    assert r.status_code == 200 and "8 h of work" in r.content.decode().replace("\xa0", " ")
    cat.recompute_values()
    world.bread.refresh_from_db()
    assert world.bread.value_total > before and world.bread.cycle_days == 2
    assert OrderLine.objects.get(pk=line.pk).price_uniq == before
    event = AuditEvent.objects.filter(verb="offer.updated").latest("id")
    assert event.data["fields"] == ["cycle_days", "direct_minutes_per_batch"]


def test_another_size_of_a_go_reminds_of_what_is_needed(world, client):
    client.force_login(world.baker.user)
    data = {"go": "80", "work_h": "4", "days": "1", "setup_m": "30", "least_go": "20"}
    text = client.post(part(world.bread, "time"), data, follow=True).content.decode()
    assert "those amounts are for one go" in text
    world.bread.refresh_from_db()
    assert (world.bread.batch_size, world.bread.min_batch) == (80, 20)
    text = client.get(part(world.bread, "time")).content.decode()
    assert 'value="20"' in text  # and the answer is there the next time
    client.post(part(world.bread, "time"), {**data, "least_go": ""})
    world.bread.refresh_from_db()
    assert world.bread.min_batch == 80  # taken away again: only a whole go
    assert client.post(part(world.bread, "time"), {**data, "least_go": "90"}).status_code == 200  # more than one go


def test_booked_dates_keep_their_length_and_the_others_follow(client):
    course = ServiceWorld(capacity=5, duration=60, travel=0, place="unit")
    booked, free = course.slot(days=2), course.slot(days=9)
    services.book(course.customer(), booked)
    client.force_login(course.provider.user)
    longer = {"duration_h": "1", "duration_m": "30", "people": "8"}
    text = client.post(part(course.offer, "time"), longer).content.decode()
    assert "People have booked dates already" in text
    course.offer.refresh_from_db()
    assert course.offer.duration_minutes == 60  # nothing changed
    client.post(part(course.offer, "words"), {"description": "Bring a mat."})  # words can always change
    course.offer.refresh_from_db()
    assert course.offer.description == "Bring a mat."

    services.cancel_slot(booked, course.provider)
    assert client.post(part(course.offer, "time"), longer).status_code == 302
    course.offer.refresh_from_db()
    free = ServiceSlot.objects.get(pk=free.pk)
    assert (course.offer.duration_minutes, course.offer.capacity) == (90, 8)
    assert free.ends_at - free.starts_at == timedelta(minutes=90) and free.capacity_left == 8


def test_a_date_that_took_place_is_paid_as_it_was_agreed():
    course = ServiceWorld(capacity=5, duration=60, travel=0, place="unit")
    slot = course.slot(days=1)
    booking = services.book(course.customer(), slot)
    ServiceSlot.objects.filter(pk=slot.pk).update(
        starts_at=timezone.now() - timedelta(hours=3), ends_at=timezone.now() - timedelta(hours=2)
    )
    services.mark_performed(ServiceSlot.objects.get(pk=slot.pk), course.provider)
    with pytest.raises(cat.CatalogueError):
        cat.update_offer(course.provider, course.offer, duration_minutes=120)
    booking.refresh_from_db()
    services.confirm_performed(booking, booking.customer)
    assert HoursEntry.objects.get().minutes == 60
    course.offer.refresh_from_db()
    assert cat.update_offer(course.provider, course.offer, duration_minutes=120).duration_minutes == 120


def test_an_offer_leaves_the_market_and_comes_back(world, client):
    buyer = world.buyer()
    line = services.place_order(buyer, world.bread, D(2))
    services.create_standing_order(buyer, world.bread, 1, "week", first_date=services.today() + timedelta(days=3))
    client.force_login(world.baker.user)
    text = client.get(take_out(world.bread)).content.decode()
    assert "What is agreed already stays: 1 order." in text
    r = client.post(take_out(world.bread), follow=True)
    text = r.content.decode()
    assert "It is out of the market." in text and "Put it back into the market" in text
    world.bread.refresh_from_db()
    assert world.bread.status == "paused" and world.bread not in services.search_offers(buyer, "bread")
    with pytest.raises(services.MarketError):
        services.place_order(buyer, world.bread, D(1))
    assert OrderLine.objects.get(pk=line.pk).status == OrderLine.IN_PRODUCTION  # what is ordered is still made
    note = Notification.objects.get(member=buyer)
    assert "Your order that repeats waits" in note.text and note.url == reverse("market:my_orders")
    assert StandingOrder.objects.get().status == "active"
    assert client.post(take_out(world.bread), follow=True).status_code == 200  # twice does no harm
    assert Notification.objects.filter(member=buyer).count() == 1

    cat.recompute_values()
    world.bread.refresh_from_db()
    assert world.bread.status == "paused"  # it does not come back by itself
    client.post(reverse("catalogue:publish", args=[world.bread.pk]))
    world.bread.refresh_from_db()
    assert world.bread.status == "active" and services.place_order(buyer, world.bread, D(1))


def test_who_needs_it_is_told(world, client):
    client.force_login(world.miller.user)
    assert "Bakery cannot work without it" in client.get(take_out(world.mill)).content.decode()
    mail.outbox.clear()
    client.post(take_out(world.mill))
    note = Notification.objects.get(member=world.baker)
    assert "Nobody in Unicorn makes Flour for now" in note.text
    assert note.url == reverse("catalogue:recipe", args=[world.bread.pk])
    assert [m.to for m in mail.outbox] == [[world.baker.user.email]]


def test_nobody_is_told_when_somebody_else_makes_the_same(world):
    other = make_member("second@x.org", "Second")
    unit = unit_for(other, "second-mill")
    flour = cat.create_offer(other, unit, world.mill.item, batch_size=D(10), direct_minutes_per_batch=60)
    cat.publish_offer(flour, other)
    assert cat.who_needs(world.mill) == []
    cat.take_out(world.miller, world.mill)
    assert not Notification.objects.filter(member=world.baker).exists()
    cat.recompute_values()
    world.bread.refresh_from_db()
    assert world.bread.status == "active"


def test_an_offer_that_waits_for_euros_can_be_taken_out_for_good(world):
    Offer.objects.filter(pk=world.bread.pk).update(status="paused", paused_for_euros=True)
    offer = cat.take_out(world.baker, world.bread)
    assert offer.status == "paused" and not offer.paused_for_euros  # the shared euros do not bring it back


def test_only_who_works_there_changes_an_offer(world, client):
    client.force_login(world.buyer().user)
    for url in (change_page(world.bread), part(world.bread, "words"), part(world.bread, "time"), take_out(world.bread)):
        assert client.get(url).status_code == 403 and client.post(url, {}).status_code in (403, 405), url
    world.bread.refresh_from_db()
    assert world.bread.status == "active" and world.bread.description == ""
    text = client.get(reverse("catalogue:offer", args=[world.bread.pk])).content.decode()
    assert change_page(world.bread) not in text
    client.force_login(world.baker.user)
    text = client.get(reverse("catalogue:offer", args=[world.bread.pk])).content.decode()
    assert change_page(world.bread) in text
    assert client.get(part(world.bread, "how")).status_code == 404  # a product is ordered: nothing to choose
    assert client.get(part(world.bread, "colour")).status_code == 404


def test_the_answers_of_an_offer_are_the_answers_of_the_path(garden):
    course = ServiceWorld(capacity=5, duration=90, travel=15)
    for offer in (garden.offer, course.offer, World().bread):
        answers = offering.answers_of(offer)
        same = {k: getattr(offer, k) for k in offering.offer_fields(answers)}
        same["description"] = offer.description
        assert {k: v or None for k, v in offering.offer_fields(answers).items()} == {
            k: v or None for k, v in same.items()
        }


def test_a_course_keeps_its_dates_and_a_job_its_hours(garden, client):
    """People book a date or ask for hours: the two are different items, so an offer cannot turn into the other."""
    course = ServiceWorld(capacity=5)
    client.force_login(course.provider.user)
    text = client.get(part(course.offer, "how")).content.decode()
    assert "They ask me" not in text and "At my place" in text
    client.post(part(course.offer, "how"), {"place": "unit", "booking": "ask"})
    course.offer.refresh_from_db()
    assert (course.offer.booking_mode, course.offer.place, course.offer.travel_minutes) == ("sessions", "unit", 0)
    client.force_login(garden.ada.user)
    text = client.get(part(garden.offer, "how")).content.decode()
    assert "They ask me" in text and "They choose a time" in text and "I set the dates" not in text
    client.post(part(garden.offer, "how"), {"booking": "free_time", "place": "online"})
    garden.offer.refresh_from_db()
    assert (garden.offer.booking_mode, garden.offer.place) == ("free_time", "online")
