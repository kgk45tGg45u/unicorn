"""The pages of a workplace in everyday words, the main thing first (P15.T35)."""

import csv
from io import StringIO

import pytest
from django.urls import reverse

from apps.core.words import hm, month
from apps.units import services
from apps.units.models import HoursEntry, Unit

from .conftest import make_member
from .test_decisions import council

pytestmark = pytest.mark.django_db


@pytest.fixture
def just_logged_in(monkeypatch):
    monkeypatch.setattr("allauth.account.internal.flows.reauthentication.did_recently_reauthenticate", lambda r: True)


def look(client, name, unit, **params):
    r = client.get(reverse(f"units:{name}", args=[unit.slug]), params)
    assert r.status_code == 200
    return r.content.decode()


def kitchen():
    """Three people who help for free; their hours are typed in by hand."""
    unit, people = council()
    Unit.objects.filter(pk=unit.pk).update(kind="social")
    unit.refresh_from_db()
    return unit, people


def work(member, unit, minutes, note):
    return services.record_hours_by_hand(member, unit, services.today(), minutes, note)


def test_somebody_who_works_alone_reads_nothing_about_colleagues(client):
    ada = make_member("ada@x.org", "Ada")
    unit = services.open_unit(ada, {"name": "Byte Help", "kind": "service", "mode": "on_order"})
    client.force_login(ada.user)
    page = look(client, "unit", unit)
    assert "You work here alone." in page and "What I have to do" in page and "Helps people" in page
    for gone in ("Our decisions", "Our rules", "Look at the hours of the others", "contact person"):
        assert gone not in page
    assert "One person works here, so no rules are needed." in look(client, "rules", unit)


def test_a_group_sees_first_who_would_like_to_join(client):
    unit, people = kitchen()
    bo = make_member("bo@x.org", "Bo")
    services.request_to_join(unit, bo, "I like cooking.")
    client.force_login(people[0].user)
    page = look(client, "unit", unit)
    assert page.index("I like cooking.") < page.index("What we offer") < page.index("Our decisions")
    assert "You are the contact person at the moment." in page and "Look at the hours of the others" in page
    client.force_login(bo.user)
    page = look(client, "unit", unit)
    assert "You asked to work here." in page and "I like cooking." not in page and "Our decisions" not in page


def test_all_usual_hours_are_confirmed_with_one_press_and_too_many_need_a_reason(client, just_logged_in):
    unit, people = kitchen()
    first, second = work(people[1], unit, 120, "cooked"), work(people[2], unit, 90, "washed up")
    much = work(people[1], unit, 60, "cleaned")
    HoursEntry.objects.filter(pk=much.pk).update(needs_extra_approval=True)
    mine = work(people[0], unit, 30, "planned")
    client.force_login(people[0].user)
    page = look(client, "approve", unit)
    assert "Yes, all 2 are right" in page and "more than one person should work in a week" in page
    assert "cooked" in page and "planned" not in page  # nobody looks at their own hours
    url = reverse("units:approve", args=[unit.slug])
    client.post(url, {"entry": [first.pk, second.pk], "answer": "approve"})
    client.post(url, {"entry": [much.pk, mine.pk], "answer": "approve"})
    status = dict(HoursEntry.objects.values_list("pk", "status"))
    assert (status[first.pk], status[second.pk]) == ("paid", "paid")
    assert (status[much.pk], status[mine.pk]) == ("submitted", "submitted")
    client.post(url, {"entry": much.pk, "answer": "reject", "reason": "We stopped at five."})
    much.refresh_from_db()
    assert much.status == "rejected" and "We stopped at five." in look(client, "unit_hours", unit)


def test_a_question_to_the_colleagues(client, just_logged_in):
    unit, people = kitchen()
    client.force_login(people[0].user)
    assert "There is nothing to decide at the moment." in look(client, "decisions", unit)
    client.post(reverse("units:decisions", args=[unit.slug]), {"title": "Shall we close in August?", "text": ""})
    decision = unit.decisions.get()
    url = reverse("units:decision", args=[decision.pk])
    page = client.get(url).content.decode()
    assert "I do not mind" in page and "M0 asks" in page
    for p, answer in zip(people, ("yes", "yes", "abstain"), strict=True):
        client.force_login(p.user)
        client.post(reverse("units:decision_vote", args=[decision.pk]), {"vote": answer})
    page = client.get(url).content.decode()
    assert "The answer is yes." in page and "what is decided already" in look(client, "decisions", unit)


def test_the_hours_of_a_month_can_be_looked_up_and_taken_along(client):
    unit, people = kitchen()
    work(people[0], unit, 150, "cooked")
    client.force_login(people[0].user)
    today = services.today()
    page = look(client, "report", unit)
    assert f"Hours in {month(today)}" in page and f"{hm(150)} in all" in page and "Helped for free" in page
    before = look(client, "report", unit, year=today.year - 1, month=today.month)
    assert "Nobody wrote down hours in this month." in before
    r = client.get(reverse("units:report", args=[unit.slug]), {"format": "csv"})
    assert ["worker", "M0", "150"] in list(csv.reader(StringIO(r.content.decode())))
