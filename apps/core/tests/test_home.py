"""The home page that asks "What do you want to do?" (P15.T31): what waits comes first, from every part of the app."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.catalogue import services as cat
from apps.core import waiting
from apps.market import conversations, hourly
from apps.market import services as market
from apps.market.tests.conftest import World, defaults_loaded, fund, make_member, unit_for  # noqa: F401
from apps.tickets import services as tickets
from apps.tickets.models import Notification
from apps.units import services as units
from apps.votes import services as votes

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def garden():
    """Anna helps in gardens by the hour; Ben is her customer."""

    class Garden:
        anna = make_member("anna@x.org", "Anna")
        ben = make_member("ben@x.org", "Ben")

    g = Garden()
    g.unit = unit_for(g.anna, "garden", kind="service")
    g.offer = cat.create_offer(
        g.anna, g.unit, cat.create_item("Garden help", "service", "h"),
        booking_mode="ask", job_min_minutes=60, job_max_minutes=240, duration_minutes=60, capacity=1,
    )  # fmt: skip
    cat.publish_offer(g.offer, g.anna)
    cat.recompute_values()
    g.offer.refresh_from_db()
    fund(g.ben, 20)
    return g


def titles(member, *kinds):
    return [w.title for w in waiting.for_member(member, kinds or None)]


def soon(hours):
    return (timezone.now() + timedelta(hours=hours)).replace(minute=0, second=0, microsecond=0)


def test_a_job_waits_first_for_the_worker_then_for_the_customer(garden, client):
    g = garden
    job = hourly.ask_job(g.ben, g.offer, 120, wished_date=market.today() + timedelta(days=2), wished_time="morning")
    assert titles(g.anna) == ["Ben asks for 2\u00a0h of Garden help"] and titles(g.ben) == []
    client.force_login(g.anna.user)
    page = client.get("/").content.decode()
    assert "Waiting for you" in page and f"/work/#job-{job.pk}" in page and "in the morning" in page
    hourly.propose_job(job, g.anna, soon(48), minutes=180)
    assert titles(g.anna) == [] and titles(g.ben) == ["Anna proposes another time for Garden help"]
    hourly.answer_proposal(job, g.ben, True)
    assert titles(g.anna) == [] and titles(g.ben) == []
    assert [c.title for c in waiting.coming_for(g.anna)] == ["Garden help for Ben"]
    assert [c.title for c in waiting.coming_for(g.ben)] == ["Anna comes: Garden help"]
    with freeze_time(soon(49)):
        assert titles(g.anna, waiting.WORK) == ["Garden help for Ben: how long did it take?"]
        hourly.report_done(job, g.anna, 150)
        assert titles(g.anna) == [] and titles(g.ben) == ["Garden help is done. Is everything right?"]
        assert waiting.coming_for(g.anna) == []


def test_a_message_waits_until_it_is_read(garden, client):
    g = garden
    message = conversations.send(g.ben, offer=g.offer, text="Do you have a ladder?")
    url = reverse("market:conversation", args=[message.conversation_id])
    assert titles(g.anna) == ["Ben wrote to you about Garden help"]
    client.force_login(g.anna.user)
    assert "Do you have a ladder?" in client.get(url).content.decode()
    assert titles(g.anna) == []
    assert Notification.objects.get(member=g.anna, url=url).read_at is not None


def test_an_order_waits_for_the_bakers_then_for_the_buyer():
    w = World()
    buyer = w.buyer()
    line = market.place_order(buyer, w.bread, 2)
    batch = f"{line.production_order.quantity.normalize():f} × Bread"
    assert titles(w.baker) == []  # the flour and the salt have to come first
    assert f"Start with {batch}" in [c.title for c in waiting.coming_for(w.baker, days=14)]
    with freeze_time(timezone.now() + timedelta(days=5)):
        assert any(t.startswith(f"Make {batch} until ") for t in titles(w.baker))
    assert titles(buyer) == []
    line.status = "ready"
    line.save()
    assert "Buyer comes to collect 2 × Bread" in titles(w.baker)
    assert titles(buyer) == ["2 × Bread: ready for you"]
    market.hand_over(line, w.baker)
    assert titles(buyer) == ["Did you get 2 × Bread?"]


def test_hours_people_and_decisions_of_a_unit_wait_for_the_colleagues():
    ada, bo, cy = (make_member(f"{n}@x.org", n.title()) for n in ("ada", "bo", "cy"))
    unit = unit_for(ada, "school", kind="social")
    units._add_worker(unit, bo)
    units.request_to_join(unit, cy, "I like children.")
    units.record_hours_by_hand(bo, unit, timezone.localdate(), 90, note="reading")
    units.open_decision(ada, unit, "New chairs?")
    found = titles(ada)
    assert "Cy would like to work with you" in found
    assert any("entry of hours to look at" in t for t in found)
    assert "Your colleagues ask: New chairs?" in found
    assert titles(cy) == []


def test_an_open_vote_waits_until_the_member_has_voted():
    ada = make_member("ada@x.org", "Ada")
    ticket = tickets.create_ticket("idea", ada, "Workshops", brief="")
    with freeze_time(timezone.now() - timedelta(days=2)):
        referendum = votes.schedule_referendum(ticket, "A workshop in every town?")
    votes.open_due_referendums()
    referendum.refresh_from_db()
    assert titles(ada) == ["Vote of all members: A workshop in every town?"]
    votes.cast(referendum, ada, "yes")
    assert titles(ada) == []


def test_what_must_be_answered_soon_comes_first():
    rows = [
        waiting.Waiting("vote", "/", kind=waiting.DECIDE, until=timezone.now() + timedelta(days=9)),
        waiting.Waiting("order", "/", kind=waiting.BUY),
        waiting.Waiting("work", "/", kind=waiting.WORK),
        waiting.Waiting("seat", "/", kind=waiting.DECIDE, until=timezone.now() + timedelta(hours=5)),
    ]
    ada = make_member("ada@x.org", "Ada")
    old, waiting.SOURCES[:] = list(waiting.SOURCES), [lambda member: rows]
    try:
        assert titles(ada) == ["seat", "work", "order", "vote"]
    finally:
        waiting.SOURCES[:] = old


def test_the_home_page_of_a_member(client):
    ada = make_member("ada@x.org", "Ada")
    fund(ada, "3.25")
    client.force_login(ada.user)
    page = client.get("/").content.decode()
    assert "Hello Ada" in page and "What do you want to do?" in page and "Waiting for you" not in page
    assert "Account balance:" in page and "<b>3.25 UNIQ</b>" in page  # one short line (owner, 2026-12-25)
    assert "other people" not in page and "<circle" not in page
    for name in ("market:index", "units:my_hours", "core:decide"):
        assert f'class="tile" href="{reverse(name)}"' in page, name
    for old in ("This month", "My workplaces", "What I ordered", "Are we on a good way?"):  # everything is still there
        assert old in page, old


def test_the_home_page_of_a_visitor_and_of_somebody_who_is_joining(client):
    from apps.members.models import Member, User

    page = client.get("/").content.decode()
    assert "Welcome to Unicorn" in page and page.count("<li>") >= 5
    user = User.objects.create_user(email="new@x.org")
    client.force_login(user)
    assert reverse("members:join_about") in client.get("/").content.decode()
    tom = make_member("tom@x.org", "Tom")
    Member.objects.filter(pk=tom.pk).update(status="applicant", joined_at=None)
    client.force_login(tom.user)
    page = client.get("/").content.decode()
    assert "Hello Tom" in page and "Sign the contract" in page and tom.number in page
    assert "0 of 2 did so far" in page and "What do you want to do?" not in page


def test_my_work_and_decide(client):
    ada = make_member("ada@x.org", "Ada")
    unit_for(ada, "garden", kind="service")
    assert client.get(reverse("core:work")).status_code == 302
    assert client.get(reverse("core:decide")).status_code == 200  # visitors may look
    client.force_login(ada.user)
    page = client.get(reverse("core:work")).content.decode()
    assert reverse("market:work", args=["garden"]) in page and reverse("units:my_hours") in page
    page = client.get(reverse("core:decide")).content.decode()
    assert reverse("votes:list") in page and reverse("tickets:new") in page
