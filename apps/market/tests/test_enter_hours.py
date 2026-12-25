"""P15.T34: "Enter my hours" asks for the hours of everything that is done, and the page of a workplace shows only what
is there."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.catalogue import services as cat
from apps.core import waiting
from apps.core.templatetags.ui_tags import hm
from apps.market import hourly
from apps.market import services as market
from apps.market.models import InputRequest, OrderLine
from apps.members import assist_services
from apps.members.tests.test_assist import act_for, signed_consent
from apps.units import services as units
from apps.units import to_enter
from apps.units.models import HoursEntry

from .conftest import ServiceWorld, fund, make_member, unit_for
from .test_hourly_jobs import Cleaning
from .test_service_inputs import WebsiteJob

pytestmark = pytest.mark.django_db
D = Decimal
HOURS = "/units/me/hours/"


def soon(hours):
    return (timezone.now() + timedelta(hours=hours)).replace(minute=0, second=0, microsecond=0)


def keys(member):
    """What asks for this member's hours now: ["job-3", "batch-1"]."""
    return [r.key for r in to_enter.for_member(member) if not r.later]


def row(member, key):
    return next(r for r in to_enter.for_member(member) if r.key == key)


def answer(client, asked, **typed):
    """Fill in a card of "Enter my hours" and press its button."""
    return client.post(asked.url, {**asked.send, "back": "hours", **typed})


def hours(member, **found):
    return HoursEntry.objects.get(member=member, **found)


class Ada:
    """One person who cleans by the hour, gives a class and bakes, with one customer for all of it."""

    def __init__(self):
        self.ada = make_member("ada@x.org", "Ada")
        self.cem = make_member("cem@x.org", "Cem")
        fund(self.cem, 30)
        work = unit_for(self.ada, "adas-work", kind="service")
        self.unit = work
        self.cleaning = self._offer(
            "Cleaning", "service", "h", booking_mode="ask", job_min_minutes=60, job_max_minutes=240,
            duration_minutes=60, capacity=1,
        )  # fmt: skip
        self.lesson = self._offer("Dancing", "service", "service", duration_minutes=60, capacity=5, place="unit")
        self.bread = self._offer("Bread", "product", "pc", batch_size=D(10), direct_minutes_per_batch=60)

    def _offer(self, name, kind, uom, **fields):
        offer = cat.create_offer(self.ada, self.unit, cat.create_item(name, kind, uom), **fields)
        cat.publish_offer(offer, self.ada)
        cat.recompute_values()
        offer.refresh_from_db()
        return offer

    def job(self, start, minutes=120):
        return hourly.accept_job(hourly.ask_job(self.cem, self.cleaning, minutes), self.ada, start)

    def batch(self, quantity=4):
        line = market.place_order(self.cem, self.bread, D(quantity))
        return market.start_production(line.production_order, self.ada)


# --- "Enter my hours" ---


def test_a_job_a_session_and_a_batch_get_their_hours_on_one_page(client):
    w = Ada()
    job = w.job(soon(20))
    slot = market.create_slot(w.ada, w.lesson, soon(24))
    market.book(w.cem, slot)
    batch = w.batch()
    with freeze_time(soon(30)):
        client.force_login(w.ada.user)
        page = client.get(HOURS).content.decode()
        assert "Cleaning for Cem" in page and f"Agreed: {hm(120)}." in page and "Dancing" in page
        assert "4 × Bread" in page and "How long did it take?" in page and "How long did you work on it?" in page
        assert all(f'id="{key}"' in page for key in keys(w.ada)) and len(keys(w.ada)) == 3

        r = answer(client, row(w.ada, f"job-{job.pk}"), time_h="2", time_m="30")
        assert r.status_code == 302 and r["Location"] == HOURS
        job.refresh_from_db()
        assert (job.status, job.real_minutes) == ("done", 150)

        r = answer(client, row(w.ada, f"slot-{slot.pk}"))
        slot.refresh_from_db()
        assert r["Location"] == HOURS and slot.status == "done"

        r = answer(client, row(w.ada, f"batch-{batch.pk}"), time_h="1", time_m="15", finished="no")
        batch.refresh_from_db()
        assert r["Location"] == HOURS and batch.status == "started"  # more hours can follow
        entry = hours(w.ada, ref_type="production_order")
        assert (entry.minutes, entry.activity, entry.note) == (75, "order", "Bread")
        page = client.get(HOURS).content.decode()
        assert f"You entered {hm(75)} so far" in page and "Cleaning for Cem" not in page
        assert "Your hours are written down." in page  # and it says so

        hourly.confirm_job(job, w.cem, accept_extra=True)
        assert hours(w.ada, ref_type="job").minutes == 150


def test_the_hours_of_a_batch_and_that_it_is_finished_go_together(client):
    w = Ada()
    batch = w.batch(quantity=4)
    client.force_login(w.ada.user)
    asked = row(w.ada, f"batch-{batch.pk}")
    assert asked.made == "4"
    page = answer(client, asked, time_h="1", finished="yes", quantity_done="many").url
    assert page == HOURS and not HoursEntry.objects.exists()  # the number was no number: nothing is written down
    batch.refresh_from_db()
    assert batch.status == "started"
    answer(client, asked, time_h="1,5", time_m="0", finished="yes", quantity_done="4")
    batch.refresh_from_db()
    assert batch.status == "done" and batch.quantity_done == 4 and hours(w.ada).minutes == 90
    assert OrderLine.objects.get().status == "ready" and keys(w.ada) == []


def test_a_batch_that_was_finished_without_hours_keeps_asking_for_them(client):
    w = Ada()
    bo = make_member("bo@x.org", "Bo")
    units.decide_join(units.request_to_join(w.unit, bo), w.ada, True)
    batch = w.batch()
    client.force_login(w.ada.user)
    answer(client, row(w.ada, f"batch-{batch.pk}"), time_h="0", time_m="0", finished="no")
    batch.refresh_from_db()
    assert batch.status == "started" and "Please say how long" in client.get(HOURS).content.decode()  # nothing was said
    answer(client, row(w.ada, f"batch-{batch.pk}"), time_h="0", time_m="0", finished="yes", quantity_done="4")
    batch.refresh_from_db()
    assert batch.status == "done" and not HoursEntry.objects.exists()
    asked = row(w.ada, f"batch-{batch.pk}")
    assert asked.line == "Finished: today" and not asked.made and keys(w.ada) == keys(bo) == [asked.key]
    waits = [x for x in waiting.for_member(w.ada) if x.url == f"{HOURS}#{asked.key}"]
    assert [x.title for x in waits] == ["4 × Bread: how long did you work on it?"]
    with freeze_time(soon(24 * 20)):
        assert keys(w.ada) == []  # not for ever
    answer(client, asked, time_h="2")
    assert keys(w.ada) == [] and keys(bo) == []
    assert row(bo, asked.key).later  # Bo may have helped: they find it under "Show more"
    assert not [x for x in waiting.for_member(bo) if "#batch-" in x.url]


def test_somebody_who_was_not_there_is_written_down_from_the_same_page(client):
    w = Ada()
    job, slot = w.job(soon(20)), market.create_slot(w.ada, w.lesson, soon(24))
    booking = market.book(w.cem, slot)
    with freeze_time(soon(30)):
        client.force_login(w.ada.user)
        for key, words in ((f"job-{job.pk}", "Cem was not there"), (f"slot-{slot.pk}", "Cem did not come")):
            said, url, send = row(w.ada, key).others[0]
            assert said == words and words in client.get(HOURS).content.decode()
            assert client.post(url, {**send, "back": "hours"})["Location"] == HOURS
        job.refresh_from_db()
        booking.refresh_from_db()
        assert job.status == booking.status == "no_show" and keys(w.ada) == []


def test_work_for_another_workplace_gets_its_hours_there_too(client):
    w = WebsiteJob()
    logo = InputRequest.objects.get(job=w.agreed_job(), item__name="Logo design")
    client.force_login(w.designer.user)
    page = client.get(HOURS).content.decode()
    assert "Logo design for Byte-Help" in page and f"Asked for: {hm(60)}." in page
    r = answer(client, row(w.designer, f"need-{logo.pk}"), time_h="1", time_m="45")
    logo.refresh_from_db()
    assert r["Location"] == HOURS and logo.status == "delivered" and hours(w.designer).minutes == 105


def test_a_time_that_is_no_time_is_asked_for_again_in_plain_words(client):
    w = Ada()
    job = w.job(soon(20))
    with freeze_time(soon(23)):
        client.force_login(w.ada.user)
        for typed, said in (
            ({"time_h": "two"}, "Please write the hours as a number, for example 1 or 1.5."),
            ({"time_h": "", "time_m": "0"}, "Please enter the hours you worked."),
            ({"time_h": "30"}, "That is too long. Please look at the hours again."),
        ):
            answer(client, row(w.ada, f"job-{job.pk}"), **typed)
            assert said in client.get(HOURS).content.decode()
        job.refresh_from_db()
        assert job.status == "booked"


def test_hf20_the_new_page_opens_no_other_way_to_enter_hours(client):
    """The rules of P15.T21 hold: ordered work gives its hours, and nobody can type in others."""
    w = Ada()
    job = w.job(soon(20))
    client.force_login(w.ada.user)
    assert keys(w.ada) == []  # not before it began
    client.post(reverse("market:enter_job", args=[job.pk, "done"]), {"time_h": "2", "back": "hours"})
    client.post(HOURS, {"unit": w.unit.pk, "date": market.today().isoformat(), "time_h": "8"})
    job.refresh_from_db()
    assert job.status == "booked" and not HoursEntry.objects.exists()
    # only the answers about hours are taken here, everything else stays on the workplace's page
    for action in ("start", "hand_over", "weekly_plan", "nonsense"):
        assert client.post(reverse("market:enter_work", args=[w.unit.slug, action])).status_code == 404
    assert client.post(reverse("market:enter_job", args=[job.pk, "accept"])).status_code == 404
    client.logout()
    with freeze_time(soon(23)):
        client.force_login(w.cem.user)  # and only from somebody who works there
        assert client.post(reverse("market:enter_job", args=[job.pk, "done"]), {"time_h": "2"}).status_code == 404
        assert client.post(reverse("market:enter_work", args=[w.unit.slug, "hours"]), {"id": 1}).status_code == 403


def test_a_helper_enters_hours_only_with_the_consent_for_it(client):
    call_command("loaddata", "contracts", verbosity=0)
    w = Ada()
    helper = make_member("helper@x.org", "Helper")
    batch, job = w.batch(), w.job(soon(20))
    url = row(w.ada, f"batch-{batch.pk}").url
    typed = {"id": batch.pk, "time_h": "1", "back": "hours"}
    orders_only = signed_consent(helper, w.ada, scopes=("orders",))
    act_for(client, helper, orders_only)
    client.post(url, typed)
    assert not HoursEntry.objects.exists()
    client.post("/assist/stop/")
    assist_services.revoke(orders_only, w.ada)
    act_for(client, helper, signed_consent(helper, w.ada, scopes=("hours_entry",)))
    assert "4 × Bread" in client.get(HOURS).content.decode()
    client.post(url, typed)
    entry = HoursEntry.objects.get()
    assert (entry.member, entry.acted_by, entry.minutes) == (w.ada, helper, 60)  # it shows who typed it in
    client.post(reverse("market:job_action", args=[job.pk, "provider_cancel"]))
    client.post(reverse("market:work_action", args=[w.unit.slug, "complete"]), {"id": batch.pk, "quantity_done": 4})
    job.refresh_from_db()
    batch.refresh_from_db()
    assert job.status == "booked" and batch.status == "started"  # hours, and nothing else


def test_a_workplace_that_is_closing_still_gets_its_hours(client):
    w = Ada()
    batch = w.batch()
    units.close_unit(w.unit, "I move away", member=w.ada)
    w.unit.refresh_from_db()
    assert w.unit.status == "closing" and keys(w.ada) == [f"batch-{batch.pk}"]
    assert "4 × Bread: are they finished?" in [x.title for x in waiting.for_member(w.ada)]
    assert units.works_in(w.ada) == [] and units.works_in(w.ada, ending=True) == [w.unit]


def test_the_page_lists_what_was_entered_and_what_happens_with_it(client):
    ada = make_member("ada@x.org", "Ada")
    client.force_login(ada.user)
    page = client.get(HOURS).content.decode()
    assert "You have no workplace yet" in page and reverse("units:list") in page
    unit = unit_for(ada, "neighbours", kind="social")
    for n in range(1, 24):
        units.record_hours(ada, unit, market.today(), n, activity="learning")
    units.create_draft(ada, unit, market.today(), 65, activity="social")
    page = client.get(HOURS).content.decode()
    assert "Neighbours: 1 hour 5 minutes" in page and "Send" in page  # the clock's time is not sent yet
    assert page.count("learning · Neighbours") == 23 and "Older ones" in page
    long = units.record_hours(ada, unit, market.today(), 24 * 60, activity="learning")
    HoursEntry.objects.filter(pk=long.pk).update(status="submitted", needs_extra_approval=True)
    assert "this needs an extra yes" in client.get(HOURS).content.decode()


# --- The page of a workplace ---

PARTS = (
    "People ask you", "Enter your hours", "New messages", "To make", "To bring", "To hand over", "What comes next",
    "When I am free", "What you wait for", "Things in use", "To be bought in a shop", "Show more",
)  # fmt: skip


def parts(client, unit):
    page = client.get(reverse("market:work", args=[unit.slug])).content.decode()
    return [p for p in PARTS if f">{p}<" in page]


def test_the_workplace_page_shows_only_what_is_there(client):
    w = Cleaning()
    client.force_login(w.provider.user)
    page = client.get(reverse("market:work", args=["clean"])).content.decode()
    assert parts(client, w.unit) == [] and "Nothing has to be done here now." in page
    c = w.customer()
    job = hourly.ask_job(c, w.offer, 150, wished_date=market.today() + timedelta(days=3), wished_time="afternoon")
    page = client.get(reverse("market:work", args=["clean"])).content.decode()
    assert parts(client, w.unit) == ["People ask you"] and f"Customer asks for {hm(150)} of Cleaning a flat" in page
    assert f'value="{job.wished_date.isoformat()}"' in page and 'value="14:00"' in page  # their wish is filled in
    accept = reverse("market:job_action", args=[job.pk, "accept"])
    client.post(accept, {"day": job.wished_date.isoformat(), "clock": "14:00"})
    job.refresh_from_db()
    assert job.status == "booked" and f"{timezone.localtime(job.starts_at):%H:%M}" == "14:00"
    assert parts(client, w.unit) == ["What comes next", "To be bought in a shop"]  # the bin bags
    client.logout()  # the days in between end the session (P14.T06)
    with freeze_time(job.starts_at + timedelta(hours=1)):
        client.force_login(w.provider.user)
        assert parts(client, w.unit) == ["Enter your hours", "To be bought in a shop"]
        done = reverse("market:enter_job", args=[job.pk, "done"])
        r = client.post(done, {"time_h": "2", "time_m": "0"})  # answered here, so they come back to here
        assert r["Location"] == reverse("market:work", args=["clean"])
        assert parts(client, w.unit) == ["To be bought in a shop", "Show more"]
        page = client.get(reverse("market:work", args=["clean"])).content.decode()
        assert f"You entered {hm(120)}. Customer is asked whether it is right." in page


def test_what_somebody_brings_for_their_own_work_is_not_asked_again(client):
    salon = ServiceWorld()
    cat.add_input(salon.provider, salon.offer, "Chair", "pc", D(1), "own_free", provided_by=salon.provider)
    market.book(salon.customer(), salon.slot())
    client.force_login(salon.provider.user)
    page = client.get(reverse("market:work", args=["hair"])).content.decode()
    assert "Chair" not in page and "Shampoo" in page
    bo = make_member("bo@x.org", "Bo")
    units.decide_join(units.request_to_join(salon.unit, bo), salon.provider, True)
    page = client.get(reverse("market:work", args=["hair"])).content.decode()
    assert "Chair" in page and "I will bring it" in page  # now a colleague waits for it


def test_a_row_on_the_home_page_has_a_button_and_leads_to_the_right_place(client):
    w = Ada()
    job, batch = w.job(soon(20)), w.batch()
    with freeze_time(soon(23)):
        client.force_login(w.ada.user)
        rows = {x.url: x.do for x in waiting.for_member(w.ada)}
        assert rows == {f"{HOURS}#job-{job.pk}": "Enter hours", f"{HOURS}#batch-{batch.pk}": "Enter hours"}
        for address in ("/", "/work/"):
            page = client.get(address).content.decode()
            assert all(f'href="{url}"' in page for url in rows) and page.count("Enter hours") == 2
