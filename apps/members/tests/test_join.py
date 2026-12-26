import re
from datetime import date
from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.members import services
from apps.members.models import Member, Signature, SiteState, User, Waitlist

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def defaults():
    call_command("load_defaults", stdout=StringIO())
    call_command("loaddata", "contracts", verbosity=0)


OTHERS_SEE = {"display_name": "Ada", "country": "DE", "postcode": "10115", "currency": ""}
PRIVATE = {
    "legal_name": "Ada Lovelace",
    "birth_date_day": "5",
    "birth_date_month": "5",
    "birth_date_year": "1990",
    "phone": "",
}


def tell(client, **over):
    """Both steps about a person; returns the answer to the second one."""
    first = {k: over.pop(k, v) for k, v in OTHERS_SEE.items()}
    response = client.post(reverse("members:join_about"), first)
    assert response.status_code == 302 and response.url == reverse("members:join_private")
    return client.post(reverse("members:join_private"), {**PRIVATE, **over})


def test_the_whole_way_from_the_email_to_the_contract(client):
    """Five small steps, and the page that says what happens next (P15.T32)."""
    page = client.get(reverse("account_signup")).content.decode()
    assert "Step 1 of 5" in page and "password" in page  # "there is no password to remember"
    response = client.post(reverse("account_signup"), {"email": "ada@example.org"}, follow=True)
    page = response.content.decode()
    assert "Step 2 of 5" in page and "ada@example.org" in page
    letter = mail.outbox[-1]
    code = re.search(r"\d{4}-\d{4}", letter.subject).group()  # seen without opening the email
    assert code in letter.body and "http" not in letter.body  # nothing to press, so nothing to be tricked with
    confirm = reverse("account_email_verification_sent")
    page = client.post(confirm, {"code": "0000-0000"}).content.decode()
    assert "This is not the right code" in page and not User.objects.get().last_login
    response = client.post(confirm, {"code": code.replace("-", "")}, follow=True)
    assert response.redirect_chain[-1][0] == reverse("members:join_about")
    page = response.content.decode()
    assert "Step 3 of 5" in page and "Successfully" not in page
    response = tell(client)
    assert response.url == reverse("members:contract")
    page = client.get(response.url).content.decode()
    assert "Step 5 of 5" in page and page.count("In simple words:") == 5
    client.post(reverse("members:contract"), {f"accept_{i}": "1" for i in range(5)})
    page = client.get(reverse("members:join_next")).content.decode()
    member = Member.objects.get()
    assert member.number in page and "The contract is signed" in page and "0 of 2 did so far" in page


def test_a_new_code_can_be_asked_for_and_the_address_put_right(client):
    client.post(reverse("account_signup"), {"email": "adda@example.org"})
    page = client.get(reverse("account_email_verification_sent")).content.decode()
    assert "Send me a new code" in page and "This is not my email address" in page
    client.post(reverse("account_email_verification_sent"), {"action": "change", "email": "ada@example.org"})
    assert mail.outbox[-1].to == ["ada@example.org"]


def test_full_signup_creates_applicant_with_encrypted_data_and_signature(client):
    user = User.objects.create_user("ada@example.org")
    client.force_login(user)
    assert tell(client).url == reverse("members:contract")
    member = Member.objects.get(user=user)
    assert member.status == Member.APPLICANT and member.country == "DE" and member.currency == "EUR"
    private = services.get_private(member)
    assert private["legal_name"] == "Ada Lovelace" and private["birth_date"] == "1990-05-05"
    assert "joining" not in client.session
    response = client.post(reverse("members:contract"), {f"accept_{i}": "1" for i in range(5)})
    assert response.url == reverse("members:join_next")
    assert Signature.objects.filter(member=member).count() == 1
    member.refresh_from_db()
    assert member.joined_at is not None
    assert member.hashes.filter(kind="email").exists()


def test_every_part_of_the_contract_is_ticked_and_the_ticks_stay(client):
    client.force_login(User.objects.create_user("ada@example.org"))
    tell(client)
    page = client.post(reverse("members:contract"), {"accept_1": "1"}).content.decode()
    assert not Signature.objects.exists()
    assert "Please tick every part" in page and page.count("Please read this part and tick it.") == 4
    assert 'name="accept_1" value="1" checked' in page


def test_the_current_contract_has_a_simple_line_for_each_part():
    from apps.members.contract_words import simple_lines
    from apps.members.models import ContractTemplate
    from apps.members.views import _parts

    template = ContractTemplate.objects.get(kind="membership", is_current=True)
    assert len(simple_lines(template)) == len(_parts(template))


def test_hf14_the_private_answers_never_go_into_the_session(client):
    client.force_login(User.objects.create_user("ada@example.org"))
    client.post(reverse("members:join_about"), OTHERS_SEE)
    client.post(reverse("members:join_private"), {**PRIVATE, "legal_name": ""})  # comes back with a question
    kept = str(dict(client.session))
    assert "Ada" in kept and "Lovelace" not in kept and "1990" not in kept


def test_the_private_step_needs_the_step_before(client):
    client.force_login(User.objects.create_user("ada@example.org"))
    assert client.get(reverse("members:join_private")).url == reverse("members:join_about")
    assert client.post(reverse("members:join_private"), PRIVATE).url == reverse("members:join_about")
    assert not Member.objects.exists()


def test_the_country_is_chosen_from_a_list_and_brings_its_money(client):
    client.force_login(User.objects.create_user("ada@example.org"))
    for wrong in ("XX", "Germany", ""):
        page = client.post(reverse("members:join_about"), {**OTHERS_SEE, "country": wrong})
        assert page.status_code == 200 and "has-problem" in page.content.decode(), wrong
    tell(client, country="PL")
    assert Member.objects.get().currency == "PLN"
    from apps.members.forms import AboutYouForm

    form = AboutYouForm({**OTHERS_SEE, "country": "PL", "currency": "EUR", **PRIVATE})
    assert form.is_valid() and form.cleaned_data["currency"] == "EUR"  # somebody in Poland who uses euros


def test_the_list_of_countries():
    from apps.core import countries

    assert len(countries.COUNTRIES) > 200 and countries.money_of("CH") == "CHF"
    codes = [code for _group, rows in countries.country_choices() for code, _name in rows]
    assert codes[0] == "DE" and len(codes) == len(set(codes)) == len(countries.COUNTRIES)
    assert all(len(money) == 3 and money.isupper() for _name, money in countries.COUNTRIES.values())


@pytest.mark.parametrize(
    "day, month, year, message",
    [
        ("31", "2", "1990", "look at the day, the month and the year again"),
        ("5", "", "1990", "look at the day, the month and the year again"),
        ("5", "5", "90", "look at the day, the month and the year again"),
        ("", "", "", "enter the day, the month and the year"),
    ],
)
def test_a_birthday_that_does_not_exist_is_asked_again(client, day, month, year, message):
    client.force_login(User.objects.create_user("ada@example.org"))
    response = tell(client, birth_date_day=day, birth_date_month=month, birth_date_year=year)
    page = response.content.decode()
    assert response.status_code == 200 and message in page and not Member.objects.exists()
    if day:
        assert f'value="{day}"' in page and f'value="{year}"' in page  # what was typed is still there


def test_under_18_is_refused(client):
    user = User.objects.create_user("kid@example.org")
    client.force_login(user)
    response = tell(client, birth_date_year=str(timezone.localdate().year - 15))
    assert response.status_code == 200
    assert "18 or older" in response.content.decode()
    assert not Member.objects.exists()


def test_waitlist_is_used_during_the_trial_year(client):
    SiteState.objects.create(pk=1, launched_at=timezone.now())
    user = User.objects.create_user("late@example.org")
    client.force_login(user)
    html = client.get(reverse("members:join_about")).content.decode()
    assert "trial year" in html
    client.logout()
    assert "waiting list" in client.get(reverse("account_signup")).content.decode()  # said before the first step
    client.force_login(user)
    client.post(reverse("members:join_about"), {"waitlist": "1"})
    assert Waitlist.objects.filter(email="late@example.org").exists()
    assert not Member.objects.exists()


def test_after_the_trial_year_joining_is_open(client):
    SiteState.objects.create(pk=1, launched_at=timezone.now().replace(year=timezone.now().year - 2))
    client.force_login(User.objects.create_user("x@example.org"))
    assert "How others see you" in client.get(reverse("members:join_about")).content.decode()


def test_non_german_notice_and_benefits_warning_are_shown(client):
    user = User.objects.create_user("fr@example.org")
    client.force_login(user)
    tell(client, country="FR", receives_benefits="on")
    html = client.get(reverse("members:join_next")).content.decode()
    assert "laws of your country" in html
    assert "What you get in Unicorn can count against it" in html


def test_waitlist_purge_deletes_invited_and_old():
    a = Waitlist.objects.create(email="a@x.org", invited_at=timezone.now())
    Waitlist.objects.create(email="b@x.org")
    assert services.purge_waitlist() == 1
    assert not Waitlist.objects.filter(pk=a.pk).exists()
    assert services.purge_waitlist(now=timezone.now().replace(year=timezone.now().year + 3)) == 1


def test_launch_when_every_founder_has_clicked():
    from apps.rules.services import set_param

    set_param("membership.founders_target", 3, decided_by="t", decided_tier="referendum", reason="test")
    founders = []
    for i in range(3):
        m = services.create_applicant(User.objects.create_user(f"f{i}@x.org"), f"f{i}", "DE")
        m.status, m.is_founder = Member.MEMBER, True
        m.save()
        founders.append(m)
    for m in founders[:2]:
        services.record_launch_click(m)
    assert SiteState.get().launched_at is None
    services.record_launch_click(founders[2])
    assert SiteState.get().launched_at is not None
    assert age_ok()


def age_ok():
    return services.age_on(date(2000, 2, 29), date(2018, 2, 28)) == 17
