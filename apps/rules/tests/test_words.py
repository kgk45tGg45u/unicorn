"""The rules in everyday words (P15.T35): every rule has its name, and what is shown can be typed back."""

import html as html_module
import re
from io import StringIO

import pytest
from django.core.management import call_command
from django.template import Context, Template
from django.urls import reverse
from freezegun import freeze_time

from apps.plan.models import PlanProposal
from apps.plan.tests.conftest import new_period
from apps.rules import words
from apps.rules.hard_frame import RULES
from apps.rules.models import Parameter
from apps.rules.services import validate_value
from apps.tickets.models import Ticket
from apps.tickets.tests.conftest import pool

pytestmark = pytest.mark.django_db
SHARE = "economy.social_share_start"  # a rule of the yearly plan


@pytest.fixture(autouse=True)
def defaults_loaded(db):
    call_command("load_defaults", stdout=StringIO())


def answers(field):
    """What a browser would send for a field that nobody has touched."""
    sent = {}
    for tag in re.findall(r"<input[^>]*>", field):
        name, value = re.search(r'name="(\w+)"', tag)[1], re.search(r'value="([^"]*)"', tag)[1]
        if 'type="radio"' not in tag or " checked" in tag:
            sent[name] = html_module.unescape(value)
    for name, options in re.findall(r'<select[^>]*name="(\w+)"[^>]*>(.*?)</select>', field, re.S):
        sent[name] = re.search(r'value="(\w+)" selected', options)[1]
    for name, text in re.findall(r'<textarea[^>]*name="(\w+)"[^>]*>(.*?)</textarea>', field, re.S):
        sent[name] = html_module.unescape(text)
    return sent


def test_every_rule_has_its_words_and_its_value_can_be_typed_back():
    template, seen = Template("{% load rule_tags %}{% rule_value rule label='New' %}"), 0
    for rule in Parameter.objects.all():
        assert rule.key in words.RULES, rule.key
        name, shown = words.name(rule), words.show(rule, rule.value)
        assert len(words.change(rule, rule.value, rule.value)) <= 160 and "_" not in name + shown, (name, shown)
        for choice in rule.choices or []:
            assert words.show(rule, choice) != choice, (rule.key, choice)
        typed = words.read(rule, answers(template.render(Context({"rule": rule}))))
        again = validate_value(key=rule.key, type=rule.type, value=typed, choices=rule.choices)
        assert again == rule.value, (rule.key, typed)
        seen += 1
    assert seen == len(words.RULES)  # and no words for a rule that is gone
    assert set(words.BASIC) == {r.id for r in RULES}


@pytest.mark.parametrize(
    "key, value, text",
    [
        ("governance.confirmers.size", 4, "4 members"),
        ("governance.unions.min_councils", 1, "1 workplace"),
        ("economy.flat_tax.max", 0.68, "68%"),
        ("tradefund.trust.late", -0.05, "-5 points"),
        ("governance.ticket_limits.purchase_auto_eur", 50, "50 euros"),
        ("plan.calendar.proposals_open", "07-01", "1 July"),
        ("economy.services.no_show_paid", False, "no"),
        ("economy.euro_priority", "tools", "the tools that are in the plan"),
        ("membership.joining_rule", "open", "everybody whose identity was checked"),
        ("governance.council.admission", "open", "everybody can start"),
        ("some.new.rule", 3, "3"),
    ],
)
def test_values_are_said_in_words(key, value, text):
    assert words.show(key, value) == text


def test_a_share_is_typed_in_percent_and_a_comma_is_understood():
    share, km = Parameter.objects.get(key=SHARE), Parameter.objects.get(key="logistics.default_cover_radius_km")
    assert words.read(share, {"percent": "2,5 %"}) == "0.025"
    assert words.read(km, {"new_value": "7,5"}) == "7.5"
    day = Parameter.objects.get(key="plan.calendar.vote_open")
    assert (
        words.read(day, {"day": "5", "month": "11"}) == "11-05" and words.read(day, {"day": "31", "month": "11"}) == ""
    )


def test_a_rule_can_be_found_and_a_basic_rule_has_no_form(client):
    member = pool(1)[0]
    page = client.get(reverse("rules:index"), {"q": "petition days"}).content.decode()
    assert "How long a petition can be signed" in page and "How old a member has to be" not in page
    assert "We found no rule" in client.get(reverse("rules:index"), {"q": "elephant"}).content.decode()
    client.force_login(member.user)
    page = client.get(reverse("rules:propose", args=["economy.uniq_per_hour"])).content.decode()
    assert "This is a basic rule." in page and 'name="reason"' not in page


def test_hf16_a_rule_of_the_plan_goes_straight_to_the_plan_or_to_a_vote(client):
    member = pool(6)[0]
    client.force_login(member.user)
    url = reverse("rules:propose", args=[SHARE])
    with freeze_time("2026-07-15 10:00:00"):
        client.force_login(member.user)
        assert "With the next plan" in client.get(url).content.decode()
        new_period()
        client.post(url, {"percent": "5", "reason": "More care", "into": "plan_proposal"})
    proposal = PlanProposal.objects.get()
    assert proposal.payload == {"key": SHARE, "value": 0.05} and "5% instead of 3%" in proposal.ticket.title
    with freeze_time("2026-12-01 10:00:00"):
        client.force_login(member.user)
        assert "With the next plan" not in client.get(url).content.decode()
        page = client.post(url, {"percent": "5", "reason": "More care"}, follow=True).content.decode()
    request = Ticket.objects.get(type="referendum_request")
    assert request.action == "change_parameter" and "Start a petition" in page
    assert not Ticket.objects.filter(type="parameter_change").exists()  # nothing is refused first
    assert Parameter.objects.get(key=SHARE).value == 0.03


def test_what_was_typed_stays_when_something_is_missing(client):
    client.force_login(pool(1)[0].user)
    url = reverse("rules:propose", args=["governance.petition.share"])
    page = client.post(url, {"percent": "70", "reason": "Because"}).content.decode()
    assert "may not be higher than 20%" in page and 'value="70"' in page and ">Because</textarea>" in page
    page = client.post(url, {"percent": "2", "reason": "Because"}).content.decode()
    assert "It is like this already." in page
