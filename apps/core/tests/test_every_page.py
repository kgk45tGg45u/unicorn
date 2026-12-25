"""Every page that can be opened without a number or a name in its address opens for everybody who may log in."""

from io import StringIO

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import URLResolver, get_resolver

from apps.members.models import User
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db

ELSEWHERE = ("backoffice/", "healthz", "accounts/logout/")  # operators only; the uptime check; the way out


def plain_pages(patterns=None, prefix=""):
    """The addresses without a number or a name in them."""
    for p in get_resolver().url_patterns if patterns is None else patterns:
        route = prefix + str(p.pattern).replace("^", "").replace("$", "").replace("\\Z", "")
        if isinstance(p, URLResolver):
            yield from plain_pages(p.url_patterns, route)
        elif "<" not in route and "(" not in route and not route.startswith(ELSEWHERE):
            yield "/" + route


@pytest.fixture
def world(db):
    call_command("load_defaults", stdout=StringIO())
    call_command("loaddata", "contracts", verbosity=0)


def visit(user):
    client = Client(raise_request_exception=False)
    client.force_login(user)
    return {page: client.get(page) for page in sorted(set(plain_pages()))}


@pytest.mark.parametrize("who", ["account", "applicant", "member"])
def test_no_page_shows_an_error(world, who):
    if who == "account":  # they typed in their email and the code, and nothing else yet
        user = User.objects.create_user("new@x.org")
    else:
        user = make_member("someone@x.org", "Someone", verified=who == "member").user
    answers = visit(user)
    assert len(answers) > 100
    assert [page for page, r in answers.items() if r.status_code >= 500] == []
    if who == "account":
        for page in ("/units/me/hours/", "/units/open/", "/me/", "/work/", "/offer/", "/sell/", "/me/world/"):
            assert answers[page].status_code == 302 and answers[page]["Location"] == "/join/", page
        assert all(answers[page].status_code == 200 for page in ("/", "/join/", "/market/", "/accounts/email/"))


def test_whoever_is_led_to_joining_is_told_why(world, client):
    client.force_login(User.objects.create_user("new@x.org"))
    assert "First a few words about you." in client.get("/units/me/hours/", follow=True).content.decode()
    assert "First a few words about you." not in client.get("/join/").content.decode()
