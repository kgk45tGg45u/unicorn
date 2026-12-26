"""The pages of the login library speak like all other pages (P15.T32, T35)."""

import re

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
from django.core import mail

from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db

# words of the library that nobody has to know
THEIRS = (
    "Two-Factor",
    "Security Key",
    "Unverified",
    "Primary",
    "Sign Out",
    "Sign In",
    "Recovery Code",
    "Authenticator",
)


@pytest.fixture
def anna(client, monkeypatch):
    """Anna is logged in and has just answered the extra check (which has its own tests in test_sensitive.py)."""
    monkeypatch.setattr("allauth.account.internal.flows.reauthentication.did_recently_reauthenticate", lambda r: True)
    member = make_member("anna@x.org", "Anna")
    EmailAddress.objects.create(user=member.user, email="anna@x.org", verified=True, primary=True)
    client.force_login(member.user)
    return member


def set_up_phone(member, name="my phone"):
    data = {"name": name, "credential": {"clientExtensionResults": {"credProps": {"rk": True}}}}
    return Authenticator.objects.create(user=member.user, type=Authenticator.Type.WEBAUTHN, data=data)


def read(client, address):
    response = client.get(address)
    assert response.status_code == 200, (address, response.status_code, response.headers.get("Location"))
    page = response.content.decode()
    text = re.sub(r"<script.*?</script>|<[^>]+>", " ", page, flags=re.S)
    assert [w for w in THEIRS if w.lower() in text.lower()] == [], address
    return page


def test_setting_up_a_phone_is_explained_and_logs_in_without_a_code(client, anna):
    page = read(client, "/accounts/2fa/")
    assert "Set up this phone or computer" in page and "If my phone gets lost" not in page  # nothing to lose yet
    page = read(client, "/accounts/2fa/webauthn/add/")
    # Without this tick the phone would only be a second question after the code, and logging in would be harder.
    assert re.search(r'<input[^>]*name="passwordless"[^>]*checked', page) and 'id="mfa_webauthn_add"' in page


def test_the_phones_and_the_emergency_codes(client, anna):
    phone = set_up_phone(anna)
    RecoveryCodes.activate(anna.user)
    page = read(client, "/accounts/2fa/")
    assert "It is set up on 1 device" in page and "You have 10 emergency codes left." in page
    page = read(client, "/accounts/2fa/webauthn/")
    assert "my phone" in page and "not used yet" in page
    assert "Take “my phone” off?" in read(client, f"/accounts/2fa/webauthn/keys/{phone.pk}/remove/")
    assert 'value="my phone"' in read(client, f"/accounts/2fa/webauthn/keys/{phone.pk}/edit/")
    page = read(client, "/accounts/2fa/recovery-codes/")
    code = RecoveryCodes(Authenticator.objects.get(type="recovery_codes")).get_unused_codes()[0]
    assert code in page and "Write them down now" in page
    letter = client.get("/accounts/2fa/recovery-codes/download/").content.decode()
    assert code in letter and letter.startswith("Emergency codes for Unicorn")
    assert "The old ones stop working at once" in read(client, "/accounts/2fa/recovery-codes/generate/")


def test_after_the_code_the_phone_is_asked_for_or_an_emergency_code(client, monkeypatch):
    monkeypatch.setattr("allauth.mfa.webauthn.internal.auth.begin_authentication", lambda user=None: {})
    member = make_member("anna@x.org", "Anna")
    EmailAddress.objects.create(user=member.user, email="anna@x.org", verified=True, primary=True)
    set_up_phone(member)
    codes = RecoveryCodes.activate(member.user).get_unused_codes()
    client.post("/accounts/login/code/", {"email": "anna@x.org"})
    code = re.search(r"\d{4}-\d{4}", mail.outbox[-1].body)[0]
    response = client.post("/accounts/login/code/confirm/", {"code": code})
    assert response.url == "/accounts/2fa/authenticate/"
    page = read(client, response.url)
    assert "One more step" in page and "I do not have my phone here" in page and 'id="js_data"' in page
    page = client.post(response.url, {"code": "wrong"}).content.decode()
    assert '<details class="more" open>' in page and "This is not the right code" in page
    assert client.post(response.url, {"code": codes[0]}).status_code == 302
    assert client.get("/me/").status_code == 200


def test_the_addresses_and_how_to_change_them(client, anna):
    EmailAddress.objects.create(user=anna.user, email="new@x.org", verified=True)
    EmailAddress.objects.create(user=anna.user, email="old@x.org", verified=False)
    page = read(client, "/accounts/email/")
    assert page.index("anna@x.org") < page.index("new@x.org") and "Unicorn writes to this one." in page
    assert "Not confirmed yet: we have to send a code there." in page
    page = client.post("/accounts/email/", {"email": "new@x.org", "action_primary": ""}, follow=True).content.decode()
    assert "From now on Unicorn writes to this address." in page
    anna.user.refresh_from_db()
    assert anna.user.email == "new@x.org"
    page = client.post("/accounts/email/", {"email": "anna@x.org", "action_remove": ""}, follow=True).content.decode()
    assert "The address is taken off." in page and "anna@x.org" not in page


@pytest.mark.parametrize("page", ["set", "change", "reset", "reset/done", "reset/key/done", "reset/key/3-abc"])
def test_nobody_can_set_a_password(client, anna, page):
    """docs/08 section 3: no passwords are stored."""
    typed = {"password1": "a-long-Passw0rd", "password2": "a-long-Passw0rd"}
    response = client.post(f"/accounts/password/{page}/", typed, follow=True)
    assert "There are no passwords in Unicorn." in response.content.decode()
    anna.user.refresh_from_db()
    assert not anna.user.has_usable_password()
    client.logout()
    assert client.get(f"/accounts/password/{page}/").url == "/accounts/login/"


def test_logging_out_is_asked_once(client, anna):
    assert "Do you want to log out?" in read(client, "/accounts/logout/")
    assert "You are logged out." in client.post("/accounts/logout/", follow=True).content.decode()
    assert client.get("/me/").status_code == 302
