"""Hours typed in by hand (owner, 2026-12-20, P15.T21): only in social units and plan projects, and checked by the
member served or by two random members of the area when one person works alone."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.members.models import Member
from apps.tickets.tests.conftest import answer, open_seats, pool
from apps.units import services
from apps.units.models import HoursEntry
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db


def today():
    return timezone.now().astimezone(services.BERLIN).date()


def unit_of(member, kind, name=None, **kw):
    data = {"name": name or f"A {kind} unit", "kind": kind, "mode": "on_order", "reason": "people", **kw}
    return services.open_unit(member, data)


def test_hf20_hand_hours_refused_outside_social_and_projects():
    me = make_member()
    for kind in ("service", "production", "courier"):
        unit = unit_of(me, kind)
        with pytest.raises(services.UnitError, match="come from what people order"):
            services.record_hours_by_hand(me, unit, today(), 60)
        with pytest.raises(services.UnitError):
            services.start_timer(me, unit)
    with pytest.raises(services.UnitError):
        services.record_hours_by_hand(me, services.coordination_unit(), today(), 60)
    assert not HoursEntry.objects.exists()


def test_with_two_workers_the_council_approves_hand_hours():
    a, b = make_member("a@x.org", "Ada"), make_member("b@x.org", "Bo")
    unit = unit_of(a, "social")
    services.decide_join(services.request_to_join(unit, b), a, True)
    entry = services.record_hours_by_hand(a, unit, today(), 90, note="a visit")
    assert (entry.status, entry.activity, entry.by_hand, entry.check_ticket) == ("submitted", "social", True, None)
    services.approve_hours(entry, b)
    entry.refresh_from_db()
    assert entry.status == "paid"


def test_the_member_served_confirms_and_the_hours_are_paid():
    me, served = make_member("a@x.org", "Ada"), make_member("s@x.org", "Sam")
    unit = unit_of(me, "social")
    entry = services.record_hours_by_hand(me, unit, today(), 120, served=served)
    assert entry.status == "submitted" and entry.served_member == served and entry.check_ticket is None
    with pytest.raises(services.UnitError):
        services.approve_hours(entry)  # the system never approves them on its own
    with pytest.raises(services.UnitError):
        services.served_answer(entry, make_member("x@x.org", "Xi"), True)
    services.served_answer(entry, served, True)
    entry.refresh_from_db()
    assert entry.status == "paid" and entry.approvals.get().approver == served
    with pytest.raises(services.UnitError):
        services.record_hours_by_hand(me, unit, today(), 30, served=me)  # never oneself


def test_a_no_from_the_member_served_or_silence_goes_to_random_members():
    me, served = make_member("a@x.org", "Ada"), make_member("s@x.org", "Sam")
    pool(3)
    unit = unit_of(me, "social")
    first = services.record_hours_by_hand(me, unit, today(), 60, served=served)
    services.served_answer(first, served, False, "I was not at home that day")
    first.refresh_from_db()
    assert first.check_ticket.type == "hours_check" and "not at home" in first.check_ticket.brief_md
    second = services.record_hours_by_hand(me, unit, today(), 45, served=served)
    assert services.hand_hours_due() == 0  # not yet
    assert services.hand_hours_due(timezone.now() + timedelta(hours=49)) == 1
    second.refresh_from_db()
    assert second.check_ticket is not None
    with pytest.raises(services.UnitError):
        services.served_answer(second, served, True)  # too late: random members look at it now


def _area(members, postcode, country="DE"):
    Member.objects.filter(pk__in=[m.pk for m in members]).update(postcode=postcode, country=country)


def test_two_random_members_of_the_area_check_and_pay():
    me = make_member()
    near, far = pool(3, "n"), pool(4, "f")
    _area(near, "04109")
    _area(far, "80331")
    unit = unit_of(me, "social", postcode="04177", country="DE")
    entry = services.record_hours_by_hand(me, unit, today(), 150, note="care visit")
    ticket = entry.check_ticket
    seats = open_seats(ticket)
    assert ticket.type == "hours_check" and len(seats) == 2
    assert {s.member.postcode[:2] for s in seats} == {"04"}  # from the area of the work
    for seat in seats:
        answer(seat, "yes")
    entry.refresh_from_db()
    assert entry.status == "paid" and entry.approvals.count() == 2
    assert all(a.reason.startswith("Members chosen at random said yes") for a in entry.approvals.all())


def test_with_too_few_in_the_area_or_after_the_deadline_anyone_is_drawn():
    from apps.tickets import confirm

    me = make_member()
    near, far = pool(1, "n"), pool(2, "f")
    _area(near, "04109")
    _area(far, "80331")
    pool(2, "m")  # no postcode: outside every area
    unit = unit_of(me, "social", postcode="04177")
    entry = services.record_hours_by_hand(me, unit, today(), 60)
    seats = open_seats(entry.check_ticket)
    assert len(seats) == 2 and not all(s.member.postcode.startswith("04") for s in seats)  # one lives there

    olu = make_member("o@x.org", "Olu")
    other = unit_of(olu, "social", name="Second", postcode="80999")
    entry2 = services.record_hours_by_hand(olu, other, today(), 60)
    seats = open_seats(entry2.check_ticket)
    assert {s.member.postcode[:2] for s in seats} == {"80"}  # exactly two live there
    confirm.process_deadlines(timezone.now() + timedelta(hours=80))  # both were silent
    replacements = [s for s in open_seats(entry2.check_ticket) if s.replaces_id]
    assert len(replacements) == 2 and not any(s.member.postcode.startswith("80") for s in replacements)


def test_one_checkers_no_is_final_and_leaves_the_petition():
    """Owner, 2026-12-25 (P15.T27): no panel of 12 for a few hours of work."""
    from apps.tickets.models import Notification

    me = make_member()
    pool(16)
    unit = unit_of(me, "social")
    entry = services.record_hours_by_hand(me, unit, today(), 600, note="all day")
    first, _second = open_seats(entry.check_ticket)
    answer(first, "no")
    entry.refresh_from_db()
    ticket = entry.check_ticket
    assert entry.status == "rejected" and "said no" in entry.rejection_reason
    assert open_seats(ticket, "panel") == [] and ticket.status == "rejected"
    assert ticket.petition_until > timezone.now() + timedelta(days=13)
    told = Notification.objects.filter(member=me).latest("pk")
    assert (
        "send them again" in told.text
        and "collect signatures" in told.text
        and told.url == f"/tickets/{ticket.number}/"
    )


def test_checkers_who_never_answer_have_not_said_no():
    from apps.tickets import confirm

    me = make_member()
    pool(20)
    entry = services.record_hours_by_hand(me, unit_of(me, "social"), today(), 60)
    now = timezone.now()
    for i in range(1, 4):  # both seats and their two replacements each stay silent
        confirm.process_deadlines(now + timedelta(days=4 * i))
    entry.refresh_from_db()
    assert entry.status == "submitted" and entry.check_ticket.status == "panel"
    assert len(open_seats(entry.check_ticket, "panel")) == 12


def test_a_vote_of_all_members_after_a_no_pays_the_hours_once():
    from apps.votes.tests.test_outcomes import forced_vote

    me = make_member()
    members = pool(14)
    entry = services.record_hours_by_hand(me, unit_of(me, "social"), today(), 90)
    answer(open_seats(entry.check_ticket)[0], "no")
    entry.refresh_from_db()
    assert entry.status == "rejected"
    forced_vote(entry.check_ticket, members, members[:8], ["yes"] * 6 + ["no"] * 2)
    entry.refresh_from_db()
    assert entry.status == "paid" and entry.rejection_reason == "" and entry.check_ticket.status == "done"
    assert entry.approvals.get().reason.startswith("All members voted yes")


def test_hours_whose_month_closed_while_they_waited_are_paid_in_the_open_month():
    from apps.ledger.models import Period

    a, b = make_member("a@x.org", "Ada"), make_member("b@x.org", "Bo")
    unit = unit_of(a, "social")
    services.decide_join(services.request_to_join(unit, b), a, True)
    entry = services.record_hours_by_hand(a, unit, today(), 60)
    last_month = Period.objects.create(year=2020, month=1, status="closed", tax_rate=Decimal("0.5"))
    HoursEntry.objects.filter(pk=entry.pk).update(period=last_month)
    entry.refresh_from_db()
    services.approve_hours(entry, b)
    entry.refresh_from_db()
    assert entry.status == "paid" and entry.period.status == "open" and entry.transaction.period == entry.period


def _running_plan(unit, hours):
    from apps.plan.models import InvestmentItem, PlanPeriod, PlanVariant

    year = today().year
    period = PlanPeriod.objects.create(starts_on=date(year, 1, 1), ends_on=date(year, 12, 31), status="running")
    variant = PlanVariant.objects.create(period=period, name="The plan")
    period.adopted_variant = variant
    period.save()
    InvestmentItem.objects.create(variant=variant, title="A workshop", unit=unit, hours=Decimal(hours))


def test_a_plan_project_takes_hand_hours_up_to_the_plans_hours():
    a, b = make_member("a@x.org", "Ada"), make_member("b@x.org", "Bo")
    unit = unit_of(a, "production", name="Workshop builders")
    services.decide_join(services.request_to_join(unit, b), a, True)
    with pytest.raises(services.UnitError):
        services.record_hours_by_hand(a, unit, today(), 60)
    _running_plan(unit, 3)
    entry = services.record_hours_by_hand(a, unit, today(), 120)
    assert entry.activity == "project"
    with pytest.raises(services.UnitError, match="gives this project 3.h"):
        services.record_hours_by_hand(b, unit, today(), 90)
    assert services.record_hours_by_hand(b, unit, today(), 60).status == "submitted"


def test_the_timer_types_hours_in_only_where_allowed():
    me = make_member()
    social = unit_of(me, "social")
    services.start_timer(me, social)
    entry = services.stop_timer(me, timezone.now() + timedelta(minutes=30))
    assert entry.by_hand and entry.activity == "social" and entry.status == "draft"
    services.submit_hand_draft(entry)
    entry.refresh_from_db()
    assert entry.status == "submitted" and entry.check_ticket is not None  # alone, nobody named: a check


def test_the_page_offers_the_form_only_for_social_units_and_projects(client):
    me = make_member()
    service = unit_of(me, "service", name="Byte Help")
    client.force_login(me.user)
    page = client.get(reverse("units:my_hours")).content.decode()
    assert "On which day?" not in page and "Nothing is waiting for your hours now." in page
    assert "Your hours come from what people order from you." in page
    r = client.post(reverse("units:my_hours"), {"unit": service.pk, "date": today().isoformat(), "time_h": "2"})
    assert r.status_code == 302 and not HoursEntry.objects.exists()
    social = unit_of(me, "social", name="Neighbours")
    page = client.get(reverse("units:my_hours")).content.decode()
    assert "On which day?" in page and f'name="unit" value="{social.pk}"' in page and "Byte Help" not in page
    served = make_member("s@x.org", "Sam")
    typed = {"unit": social.pk, "date": today().isoformat(), "time_h": "1", "time_m": "15", "served": served.number}
    page = client.post(reverse("units:my_hours"), {**typed, "served": "M-0000-0000"}).content.decode()
    assert "There is no member with the number M-0000-0000." in page and 'value="1"' in page  # nothing typed is lost
    assert not HoursEntry.objects.exists()
    page = client.post(reverse("units:my_hours"), typed, follow=True).content.decode()
    entry = HoursEntry.objects.get()
    assert entry.served_member == served and entry.minutes == 75
    assert "Now Sam is asked whether they are right." in page and "Sam is asked" in page
    client.force_login(served.user)
    page = client.get(reverse("units:my_hours")).content.decode()
    ask = reverse("units:confirm_served", args=[entry.pk])
    assert ask in page and ask in client.get("/").content.decode()


def test_the_member_served_answers_on_the_page_and_reads_what_happens(client, monkeypatch):
    monkeypatch.setattr(  # the extra check with a code has its own test (apps/members/tests/test_sensitive.py)
        "allauth.account.internal.flows.reauthentication.did_recently_reauthenticate", lambda request: True
    )
    me, served = make_member("a@x.org", "Ada"), make_member("s@x.org", "Sam")
    pool(3)
    unit = unit_of(me, "social")
    first, second = (services.record_hours_by_hand(me, unit, today(), n, served=served) for n in (90, 45))
    client.force_login(served.user)
    page = client.get(reverse("units:confirm_served", args=[first.pk])).content.decode()
    assert "Did Ada work 1 hour 30 minutes for you?" in page and "Yes, this is right" in page
    r = client.post(reverse("units:confirm_served", args=[first.pk]), {"answer": "yes"}, follow=True)
    first.refresh_from_db()
    assert r.redirect_chain[0][0] == "/" and "Ada gets the UNIQ for this work now." in r.content.decode()
    assert first.status == "paid"
    no = {"answer": "no", "reason": "It was only half an hour"}
    r = client.post(reverse("units:confirm_served", args=[second.pk]), no, follow=True)
    second.refresh_from_db()
    assert "Two members chosen at random look at it now." in r.content.decode() and second.check_ticket is not None
