import re

import pytest
from django.core import mail

from apps.members.models import User

pytestmark = pytest.mark.django_db


def test_signup_with_only_an_email_creates_user_without_password(client):
    response = client.post("/accounts/signup/", {"email": "new@example.org"})
    assert response.status_code in (200, 302)
    user = User.objects.get(email="new@example.org")
    assert not user.has_usable_password()


def test_login_by_code_works(client):
    User.objects.create_user("a@example.org")
    from allauth.account.models import EmailAddress

    user = User.objects.get(email="a@example.org")
    EmailAddress.objects.create(user=user, email=user.email, verified=True, primary=True)
    response = client.post("/accounts/login/code/", {"email": "a@example.org"}, follow=True)
    assert response.status_code == 200
    code = re.search(r"\b(\d{4}-\d{4})\b", mail.outbox[-1].body).group(1)  # figures only: easy on a phone
    assert code in mail.outbox[-1].subject and "Send me a new code" in response.content.decode()
    response = client.post("/accounts/login/code/confirm/", {"code": code}, follow=True)
    assert response.context["user"].is_authenticated


def test_the_login_page_asks_for_the_email_and_has_the_passkey_button(client):
    """The code comes first, because everyone has an email; the passkey needs to be set up before (P15.T32)."""
    html = client.get("/accounts/login/").content.decode()
    assert 'action="/accounts/login/code/"' in html and 'name="email"' in html
    assert 'id="passkey_login"' in html and "passkey" in html
    assert html.index("login code") < html.index("passkey")


def test_an_unknown_address_gets_no_hint_on_the_page(client):
    response = client.post("/accounts/login/code/", {"email": "nobody@example.org"}, follow=True)
    page = response.content.decode()
    assert response.status_code == 200 and "Look into your email" in page and "do not know" not in page
