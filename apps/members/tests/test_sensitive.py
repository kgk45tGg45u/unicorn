import re
from datetime import timedelta

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.core import mail
from django.http import HttpResponse
from django.urls import path
from freezegun import freeze_time

from apps.core.decorators import sensitive_action
from apps.members import services
from apps.members.middleware import LastActiveMiddleware
from apps.members.models import Member, User
from unicorn import urls as main_urls

pytestmark = pytest.mark.django_db


@sensitive_action
def secret_view(request):
    return HttpResponse("secret")


urlpatterns = [path("secret/", secret_view), *main_urls.urlpatterns]


def login_by_code(client, email="a@x.org"):
    user = User.objects.create_user(email)
    EmailAddress.objects.create(user=user, email=email, verified=True, primary=True)
    client.post("/accounts/login/code/", {"email": email})
    code = re.search(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b", mail.outbox[-1].body).group(1)
    client.post("/accounts/login/code/confirm/", {"code": code})
    return user


def test_login_sends_the_notice_mail(client):
    login_by_code(client)
    assert any("Somebody logged in" in m.subject for m in mail.outbox)
    notice = [m for m in mail.outbox if "Somebody logged in" in m.subject][0]
    assert "If it was not you" in notice.body


def reauthenticate_by_code(client, email="a@x.org"):
    client.post("/accounts/reauthenticate/code/", {"recipient": email})
    code = re.search(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b", mail.outbox[-1].body).group(1)
    client.post("/accounts/reauthenticate/code/confirm/", {"code": code})


@pytest.mark.urls("apps.members.tests.test_sensitive")
def test_sensitive_view_needs_recent_authentication(client):
    """A login counts for 15 minutes (owner, 2026-12-25), and so does the extra check after that."""
    with freeze_time("2026-01-01 12:00:00") as clock:
        login_by_code(client)
        assert client.get("/secret/").status_code == 200
        for step in range(2):
            clock.tick(timedelta(minutes=14))
            assert client.get("/secret/").status_code == 200
            clock.tick(timedelta(minutes=2))
            response = client.get("/secret/")
            assert response.status_code == 302
            assert "reauthenticate" in response.url
            if step == 0:
                reauthenticate_by_code(client)
                assert client.get("/secret/").status_code == 200


@pytest.mark.urls("apps.members.tests.test_sensitive")
def test_a_login_of_somebody_else_or_without_a_record_does_not_count(client):
    first = login_by_code(client)
    second = User.objects.create_user("b@x.org")
    EmailAddress.objects.create(user=second, email="b@x.org", verified=True, primary=True)
    client.force_login(second)  # the same browser, another person
    assert "reauthenticate" in client.get("/secret/").url
    client.logout()
    client.force_login(first)  # logged in, but nobody wrote down how
    assert "reauthenticate" in client.get("/secret/").url
    client.logout()
    assert client.get("/secret/").status_code == 302


def test_changing_how_to_log_in_still_asks_for_the_extra_check(client):
    login_by_code(client)
    for address in ("/accounts/2fa/webauthn/add/", "/accounts/2fa/recovery-codes/generate/"):
        response = client.get(address)
        assert response.status_code == 302 and "reauthenticate" in response.url, address


@pytest.mark.urls("apps.members.tests.test_sensitive")
def test_the_extra_check_speaks_plain_words_and_leads_back(client):
    """Members meet it before they confirm hours, vote or sign (P15.T32)."""
    with freeze_time("2026-01-01 12:00:00") as clock:
        user = login_by_code(client)
        clock.tick(timedelta(minutes=16))  # the login no longer counts
        page = client.get("/secret/", follow=True).content.decode()
        assert "Is it really you?" in page and "We send a code to <b>a@x.org</b>." in page
        assert "Confirm Access" not in page and "Recipient" not in page
        goal = re.search(r'name="next" value="([^"]+)"', page).group(1)  # the page keeps where they wanted to go
        ask = {"recipient": "a@x.org", "next": goal}
        page = client.post("/accounts/reauthenticate/code/", ask, follow=True).content.decode()
        assert "Look into your email" in page and "Use another email address" not in page and f'value="{goal}"' in page
        assert "code for Unicorn" in mail.outbox[-1].subject
        confirm = "/accounts/reauthenticate/code/confirm/"
        page = client.post(confirm, {"code": "1111-1111", "next": goal}).content.decode()
        assert "This is not the right code." in page
        code = re.search(r"\b(\d{4}-\d{4})\b", mail.outbox[-1].body).group(1)
        assert client.post(confirm, {"code": code, "next": goal}, follow=True).content == b"secret"
        EmailAddress.objects.create(user=user, email="second@x.org", verified=True)
        assert "Where shall we send the code?" in client.get("/accounts/reauthenticate/code/").content.decode()


def test_the_extra_check_with_a_face_or_a_finger(client, monkeypatch):
    user = login_by_code(client)
    Authenticator.objects.create(user=user, type=Authenticator.Type.WEBAUTHN, data={"name": "My phone"})
    assert "With my face, finger or phone lock" in client.get("/accounts/reauthenticate/code/").content.decode()
    monkeypatch.setattr("allauth.mfa.webauthn.internal.auth.begin_authentication", lambda user=None: {})
    page = client.get("/accounts/2fa/webauthn/reauthenticate/").content.decode()
    assert "Is it really you?" in page and "Use my face, finger or phone lock" in page
    assert "Send me a code by email" in page and 'id="js_data"' in page


def test_last_active_updates_at_most_once_an_hour(rf):
    user = User.objects.create_user("b@x.org")
    member = services.create_applicant(user, "B", "DE")
    calls = []

    def view(request):
        calls.append(1)
        return HttpResponse("ok")

    middleware = LastActiveMiddleware(view)
    with freeze_time("2026-01-01 12:00:00") as clock:
        request = rf.get("/")
        request.member = member
        middleware(request)
        first = Member.objects.get(pk=member.pk).last_active_at
        clock.tick(timedelta(minutes=30))
        request.member = Member.objects.get(pk=member.pk)
        middleware(request)
        assert Member.objects.get(pk=member.pk).last_active_at == first
        clock.tick(timedelta(minutes=31))
        request.member = Member.objects.get(pk=member.pk)
        middleware(request)
        assert Member.objects.get(pk=member.pk).last_active_at > first
