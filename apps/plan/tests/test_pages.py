"""The pages of the plan for the year, and what the members who write the plans can do there (P15.T35)."""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.plan import apply, engine, group, services, variants
from apps.plan.models import GroupDecision, PlanProposal, PlanVariant
from apps.tickets.models import Ticket
from apps.units.models import HoursEntry
from apps.units.tests.conftest import make_member
from apps.votes.models import Referendum

from .conftest import drafting_group, new_period, running_plan

pytestmark = pytest.mark.django_db


def page(client, url, data=None):
    response = client.post(url, data, follow=True) if data is not None else client.get(url)
    assert response.status_code == 200
    return response.content.decode()


def test_the_plan_page_says_what_runs_and_what_comes_next(client):
    period, variant = running_plan(closures=["candles"], focus=["repairs"])
    with freeze_time("2026-09-20 10:00:00"):
        new_period(2027, "drafting")
        html = page(client, reverse("plan:home"))
    assert "This plan runs now" in html and "The tax is about 5%." in html and "candles, from" in html
    assert "from 1 July to 31 August · done" in html and "from 1 September to 15 October · <strong>now</strong>" in html
    assert "You can suggest something from 1 July to 31 August." in html


def test_after_the_vote_the_page_says_which_plan_was_chosen(client):
    running_plan()
    period = new_period(2027, "voting")
    chosen, other = (
        PlanVariant.objects.create(period=period, name=name, submitted=True)
        for name in ("More time for repairs", "A little greener")
    )
    with freeze_time("2026-11-15 10:00:00"):
        ticket = Ticket.objects.create(
            number="T-1", type="plan_vote", title="Which plan?", status="approved", action_payload={"period": period.pk}
        )
        Referendum.objects.create(
            ticket=ticket,
            question="Which plan?",
            method="ranked_irv",
            result={"winner": chosen.name},
            opens_at=timezone.now(),
            closes_at=timezone.now(),
            quorum_share=Decimal("0.5"),
            status="closed",
        )
        apply.adopt_plan(ticket)
    with freeze_time("2026-12-26 10:00:00"):
        html = page(client, reverse("plan:home"))
        assert "The members have chosen this plan" in html and "It starts Fri 1 Jan 2027." in html
        assert html.index("More time for repairs") < html.index("Everybody can make suggestions")  # comes first
        assert "It was not chosen" in html and "One of the plans that members can choose" not in html
        assert "<strong>now</strong>" not in html  # it has not started yet
        assert "the members have chosen it" in page(client, reverse("plan:variant", args=[chosen.pk]))
        assert "it was not chosen" in page(client, reverse("plan:variant", args=[other.pk]))


@freeze_time("2026-07-15 10:00:00")
def test_a_suggestion_says_what_it_is_for(client):
    ada = make_member("a@x.org", "Ada")
    client.force_login(ada.user)
    url = reverse("plan:propose")
    html = page(client, url, {"kind": "budget_change", "title": ""})
    assert "Please write in a few words what you suggest." in html
    html = page(client, url, {"kind": "budget_change", "title": "More hours for teaching", "brief": "Many ask for it.",
                              "category": "education_research_culture", "hours": "120,5", "eur": ""})  # fmt: skip
    assert "Your suggestion is in the list now." in html and "Give more or less for something" in html
    proposal = PlanProposal.objects.get()
    assert proposal.payload == {"category": "education_research_culture", "hours": "120.5"}


@freeze_time("2026-05-10 10:00:00")
def test_outside_these_days_the_page_shows_another_way(client):
    client.force_login(make_member("a@x.org", "Ada").user)
    html = page(client, reverse("plan:propose"))
    assert "from 1 July to 31 August" in html and "Ask for a vote" in html and 'name="title"' not in html


SEPTEMBER = "2026-09-05 10:00:00"  # the plans are being written


@pytest.fixture
def writing(client):
    """A group that writes the plans, and one of its members, who is logged in."""
    with freeze_time("2026-07-15 10:00:00"):
        ada = make_member("ada@x.org", "Ada")
        services.file_proposal(ada, "focus", "Repair more bicycles", "", {"trade_code": "bicycles"})
    with freeze_time(SEPTEMBER):
        period, g, members = _drafting(ada)
        seat = g.seats.first()
        client.force_login(seat.member.user)
    return period, g, seat, members


def _drafting(ada):
    from apps.plan import defaults
    from apps.plan.models import PlanPeriod
    from apps.tickets.tests.conftest import pool

    members = pool(24)
    period = PlanPeriod.objects.get()
    period.status = "drafting"
    period.save()
    defaults.build_default_variant(period)
    return period, group.draw_group(period, on=date(2026, 9, 1)), [ada, *members]


@freeze_time(SEPTEMBER)
def test_a_chosen_member_answers_and_writes_a_plan_step_by_step(client, writing):
    period, g, seat, _members = writing
    url = reverse("plan:group", args=[g.pk])
    assert "You were chosen. Do you take part?" in page(client, url)
    assert "Thank you for taking part!" in page(client, url, {"do": "accept"})
    page(client, url, {"do": "new_variant", "name": "More repairs"})
    plan = PlanVariant.objects.get(name="More repairs")
    # a suggestion goes into the plan when more than half of the group says yes
    html = page(client, url, {"do": "include", "proposal": PlanProposal.objects.get().pk, "variant": plan.pk})
    assert "Take “Repair more bicycles” into “More repairs”" in html
    decision = GroupDecision.objects.get()
    for s in list(group.active_seats(g))[:5]:
        decision.refresh_from_db()
        if decision.status == "open":
            group.vote(decision, s.member, True)
    assert plan.focus_items.get().text == "Repair more bicycles"
    assert "Repair more bicycles” into “More repairs”: yes" in page(client, url)
    # its hours are typed as hours and minutes
    assert "Your hours are in." in page(client, url, {"do": "hours", "time_h": "1", "time_m": "30"})
    assert HoursEntry.objects.get(ref_type="planning_group").minutes == 90
    assert "This week you have entered 1 hour 30 minutes." in page(client, url)


@freeze_time(SEPTEMBER)
def test_the_plan_is_filled_in_on_its_page_and_finished(client, writing):
    period, g, seat, members = writing
    plan = variants.create_variant(seat.member, period, "More repairs")
    url = reverse("plan:variant", args=[plan.pk])
    page(client, url, {"do": "invest", "title": "A lathe", "eur": "4000", "hours": "20"})
    html = page(client, url, {"do": "check"})
    assert "The plan spends 4000 euros, but only 0 euros will come in." in html  # so the euros have to be written too
    page(client, url, {"do": "months", "hours": "100", "eur": "2000,50"})
    page(client, url, {"do": "budget", "category": "tools", "hours": "10", "eur": "500"})
    page(client, url, {"do": "closure", "trade_code": "candles"})
    page(client, url, {"do": "focus", "text": "Teach sewing", "trade_code": ""})
    page(client, url, {"do": "summary", "summary": "We repair instead of throwing away."})
    html = page(client, f"{url}?rule=economy.outside_sales_cap_share")
    assert "The part of our work that we may sell to people outside at most" in html and 'name="percent"' in html
    page(client, url, {"do": "param", "key": "economy.outside_sales_cap_share", "percent": "40"})
    plan.refresh_from_db()
    assert plan.parameters["economy.outside_sales_cap_share"] == 0.4 and plan.summary_md.startswith("We repair")
    assert plan.expected_euros_in_per_month == ["2000.50"] * 12
    line = plan.focus_items.get()
    page(client, url, {"do": "take_out", "list": "focus", "line": line.pk})
    assert not plan.focus_items.exists()
    html = page(client, url, {"do": "submit"})
    assert "This plan is finished. Everybody can read it now." in html and "Write this plan" not in html
    assert "40% instead of 53%" in html and "A lathe: 4000 euros, 20 hours" in html and "candles, from" in html
    html = page(client, url, {"do": "take_out", "list": "invest", "line": plan.investments.get().pk})
    assert "Nobody can change it any more." in html and plan.investments.exists()


@freeze_time(SEPTEMBER)
def test_only_the_group_sees_and_uses_the_writing_part(client, writing):
    period, g, seat, members = writing
    plan = variants.create_variant(seat.member, period, "More repairs")
    outsider = next(m for m in members if not g.seats.filter(member=m).exists())
    client.force_login(outsider.user)
    url = reverse("plan:variant", args=[plan.pk])
    assert "Write this plan" not in page(client, url)
    line = plan.budget_lines.first().pk
    for data in (
        {"do": "months", "hours": "1"},
        {"do": "summary", "summary": "x"},
        {"do": "closure", "trade_code": "x"},
        {"do": "take_out", "list": "budget", "line": line},
    ):
        assert "Only the members who write the plans can change them." in page(client, url, data)
    assert plan.budget_lines.count() == 14
    html = page(client, reverse("plan:group", args=[g.pk]))
    assert "Offer my advice" in html and "Start a new plan" not in html


@freeze_time(SEPTEMBER)
def test_two_plans_are_compared_by_the_names_of_the_rules(client, writing):
    period, g, seat, _members = writing
    a = variants.create_variant(seat.member, period, "Plan A")
    b = variants.copy_variant(seat.member, a, "Plan B")
    variants.set_parameter(seat.member, b, "economy.social_share_start", 0.1)
    html = page(client, reverse("plan:compare", args=[a.pk, b.pk]))
    assert "The part of all hours for free social services at the start" in html and "<td>10%</td>" in html
    assert "The tax" in html and "<td>12%</td>" in html


def test_an_urgent_change_starts_on_the_page_of_the_rule(client, monkeypatch):
    period, variant = running_plan()
    _next, g, members = drafting_group(25)
    g.period = period
    g.save()
    writer, key = g.seats.first().member, "economy.outside_sales_cap_share"
    url = reverse("rules:propose", args=[key])
    client.force_login(writer.user)
    assert "At once" not in page(client, url)
    monkeypatch.setattr(apply, "red_months", lambda: 2)
    assert "At once" in page(client, url)
    page(client, url, {"percent": "30", "reason": "The shelves are empty", "into": "plan_emergency"})
    ticket = Ticket.objects.get(type="plan_emergency")
    assert ticket.action_payload["changes"] == {key: 0.3} and ticket.confirmations.exists()
    assert engine.D("0.05") == Decimal("0.05")
