"""The pages under "Me" and "What I can do": the main thing first, plain words, nothing lost (P15.T35)."""

import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from apps.core import acting, audit
from apps.core.models import AuditEvent
from apps.ledger import services as ledger
from apps.market.tests.conftest import fund
from apps.members import assist_services, deeds, services
from apps.members.models import Member, Vouch
from apps.units import services as units
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def recent_login(monkeypatch):
    """The member has just answered the extra check (which has its own tests in test_sensitive.py)."""
    monkeypatch.setattr("allauth.account.internal.flows.reauthentication.did_recently_reauthenticate", lambda r: True)


def page(client, name, *args, **query):
    response = client.get(reverse(name, args=args), query)
    assert response.status_code == 200, (name, response.status_code)
    return response.content.decode()


def test_me_shows_the_settings_with_what_is_chosen_now(client):
    anna = make_member("anna@x.org", "Anna")
    client.force_login(anna.user)
    html = page(client, "members:my_account")
    assert anna.number in html and "anna@x.org" in html and "Germany" in html
    assert "of your answers helped somebody" not in html  # nothing to say yet
    client.post(reverse("members:mediator_toggle"))
    client.post(reverse("members:offer_contact"), {"contact": "0170 1234567", "show": "1"})
    html = page(client, "members:my_account")
    assert "I do not want to any more" in html and "Members see this next to your offers: 0170 1234567" in html


def test_a_new_person_sees_how_many_steps_are_left(client):
    new = make_member("new@x.org", "New", verified=False)
    client.force_login(new.user)
    html = page(client, "members:my_account")
    assert "steps to go, then you are a member" in html and "New, not confirmed yet" in html


def test_my_uniq_says_what_is_there_and_what_is_set_aside(client):
    anna = make_member("anna@x.org", "Anna")
    fund(anna, 5)
    ledger.place_hold(anna, D("1.5"), "2 × Bread")
    client.force_login(anna.user)
    html = page(client, "ledger:my_uniq")
    assert "Account balance:" in html and "<b>5 UNIQ</b>" in html
    assert "1.5 UNIQ of them are set aside for what you ordered. You can use 3.5 UNIQ now." in html
    assert "For your work" in html and "after it: 5 UNIQ" in html


def test_saving_for_later_and_back(client, recent_login):
    anna = make_member("anna@x.org", "Anna")
    fund(anna, 5)
    client.force_login(anna.user)
    assert 'value="2.5"' in page(client, "ledger:retirement", amount="2.5000")  # a message may suggest an amount
    address = reverse("ledger:retirement")
    for wrong in ("a lot", "nan", "infinity"):
        html = client.post(address, {"amount": wrong, "direction": "in"}).content.decode()
        assert "Please write how many UNIQ" in html and f'value="{wrong}"' in html
    assert "not enough UNIQ" in client.post(address, {"amount": "50", "direction": "in"}).content.decode()
    html = client.post(address, {"amount": "2,5", "direction": "in"}, follow=True).content.decode()
    assert "You have saved 2.5 UNIQ for later." in html
    assert "For this month there is nothing left to take back." in html and "Take them back" not in html
    assert ledger.balance(ledger.retirement_account(anna)) == D("2.5")
    assert ledger.may_take_back(anna) == 0  # it was not there yet when the month began
    html = client.post(address, {"amount": "1", "direction": "out"}).content.decode()
    assert "Before you are 67 you can take back only a part each month." in html
    services.set_private(anna, birth_date="1950-05-05")
    assert ledger.may_take_back(anna) is None and "Take them back" in page(client, "ledger:retirement")
    html = client.post(address, {"amount": "1", "direction": "out"}, follow=True).content.decode()
    assert "1 UNIQ are back in your account." in html


def test_what_i_can_do_keeps_what_was_typed_and_says_what_happened(client):
    anna = make_member("anna@x.org", "Anna")
    client.force_login(anna.user)
    address = reverse("members:portfolio")
    html = client.post(address, {"action": "skill", "trade_name": "baking"}, follow=True).content.decode()
    assert "“baking” is on your list now." in html
    html = client.post(
        address, {"action": "availability", "hours_per_week": "a few", "note": "evenings"}
    ).content.decode()
    assert "Please write the hours as a number" in html and 'value="a few"' in html and 'value="evenings"' in html
    client.post(address, {"action": "availability", "hours_per_week": "7,5", "note": "evenings"})
    assert anna.availability.hours_per_week == D("7.5")
    assert (
        "Please write the hours as a number"
        in client.post(address, {"action": "availability", "hours_per_week": "nan"}).content.decode()
    )
    assert "Please choose what the licence is for" in client.post(address, {"action": "licence"}).content.decode()


def test_others_see_what_i_can_do_only_when_i_want_it(client):
    anna = make_member("anna@x.org", "Anna")
    units.open_unit(anna, {"name": "Anna's Bakery", "kind": "production"})
    services.add_skill(anna, "baking", "expert")
    services.set_availability(anna, "5", "evenings")
    address = reverse("members:public_profile", args=[anna.number])
    html = client.get(address).content.decode()
    assert "Anna" in html and not re.search("baking|Bakery|evenings", html, re.I)
    client.force_login(anna.user)
    client.post(reverse("members:portfolio"), {"action": "public", "public_profile": "1"})
    client.logout()
    html = client.get(address).content.decode()
    assert "Baking" in html and "Knows a lot about it" in html
    assert "Bakery" in html and "About 5 hours a week" in html and "evenings" in html


def test_confirming_somebody_asks_again_with_what_was_typed(client):
    anna, new = make_member("anna@x.org", "Anna"), make_member("new@x.org", "New", verified=False)
    client.force_login(anna.user)
    typed = {"number": "M-0000-0000", "statement": "We are neighbours."}
    html = client.post(reverse("members:vouch"), typed).content.decode()
    assert "There is no member with this number" in html
    assert 'value="M-0000-0000"' in html and "We are neighbours." in html
    html = client.post(reverse("members:vouch"), {**typed, "number": new.number}, follow=True).content.decode()
    assert "You have confirmed that you know New." in html and Vouch.objects.filter(vouchee=new).exists()


def test_refused_pages_say_why_and_lead_on(client):
    client.force_login(make_member("new@x.org", "New", verified=False).user)
    for name in ("members:vouch", "members:identity_check", "members:launch"):
        response = client.get(reverse(name))
        assert response.status_code == 403 and "You cannot open this page" in response.content.decode(), name


def test_whoever_deletes_the_account_is_told_what_is_lost(client, recent_login):
    anna = make_member("anna@x.org", "Anna")
    fund(anna, 5)
    ledger.to_retirement(anna, D(2))
    client.force_login(anna.user)
    html = page(client, "members:delete")
    assert "You still have <b>5 UNIQ</b>." in html and "Only leave" in html


# --- What a helper did for me ---


def test_every_deed_has_words_and_nothing_is_left_out(client):
    helper, helped = make_member("h@x.org", "Hanna"), make_member("p@x.org", "Paul")
    token = acting.set_helper(helper)
    try:
        audit.record(helped.number, "order.placed")
        audit.record(helped.number, "something.new")
    finally:
        acting.reset(token)
    rows = deeds.told(AuditEvent.objects.exclude(acted_by="").order_by("id"))
    assert [r["what"] for r in rows] == ["Something was ordered", "Something else was done (something.new)"]
    client.force_login(helped.user)
    html = page(client, "members:done_for_me")
    assert f"Hanna ({helper.number})" in html and "Something was ordered" in html


def test_a_signed_paper_says_what_it_allows_to_the_member_who_confirms_it(client):
    helper, helped, witness = (make_member(f"{n}@x.org", n.title()) for n in ("hanna", "paul", "omar"))
    Member.objects.filter(pk=witness.pk).update(is_identity_helper=True)
    consent = assist_services.start(helper, helped, ["orders", "comments"], 3)
    assist_services.attach_paper(consent, helper, SimpleUploadedFile("s.pdf", b"%PDF-1.4", "application/pdf"))
    client.force_login(witness.user)
    html = page(client, "members:assist")
    assert "Hanna wants to do this for them: order things, answer and write comments" in html


def test_the_recorded_actions_with_words_exist_in_the_code():
    code = "".join(
        p.read_text()
        for p in Path(settings.BASE_DIR, "apps").rglob("*.py")
        if "tests" not in p.parts and p.name != "deeds.py"
    )
    assert [verb for verb in deeds.DEEDS if f'"{verb}"' not in code] == []


def test_hf14_a_helper_sees_nothing_private_on_me(client):
    call_command("loaddata", "contracts", verbosity=0)
    helper, helped = make_member("h@x.org", "Hanna"), make_member("paul@x.org", "Paul")
    services.set_offer_contact(helped, "0170 1234567", True)
    consent = assist_services.sign_in_app(assist_services.start(helper, helped, ["orders"], 3), helped)
    client.force_login(helper.user)
    client.post(reverse("members:assist_act", args=[consent.pk]))
    html = page(client, "members:my_account")
    assert helped.number in html and "paul@x.org" not in html and "0170 1234567" not in html
    assert client.get(reverse("macro:my_world")).status_code == 403


def test_hf14_the_wage_is_never_shown_to_a_helper(client):
    from apps.macro import views as macro_views
    from apps.members.assist import assist_never  # noqa: F401  (the mark the middleware looks for)

    assert macro_views.my_world.assist_never
    anna = make_member("anna@x.org", "Anna")
    client.force_login(anna.user)
    address = reverse("macro:my_world")
    html = client.post(address, {"has_job": "yes", "wage": "a lot"}).content.decode()
    assert "Please write only a number" in html and 'value="a lot"' in html
    assert (
        "Thank you. It is saved."
        in client.post(address, {"has_job": "yes", "wage": "17,50"}, follow=True).content.decode()
    )
    assert (
        services.get_private(anna)["net_hourly_wage_eur"] == "17.50"
        and Member.objects.get(pk=anna.pk).has_capitalist_job
    )
