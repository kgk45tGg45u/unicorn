"""Every page that can be opened without a number or a name in its address opens for everybody who may log in, and
opening it changes nothing."""

import re
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.urls import URLResolver, get_resolver

from apps.bodies.tests.conftest import one_person_unit
from apps.members.models import User
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db

ELSEWHERE = ("backoffice/", "healthz", "accounts/logout/")  # operators only; the uptime check; the way out
WRITES = re.compile(r"\s*(INSERT|UPDATE|DELETE)\b[^`]*`(\w+)`", re.I)
# Who is logged in, and rows that are made when somebody first needs them. They change nothing for anybody.
FINE = {("INSERT", "django_session"), ("UPDATE", "django_session")} | {
    ("INSERT", table)
    for table in ("members_datakey", "members_sitestate", "ledger_period", "plan_planperiod", "account_emailaddress")
}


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
    """Opens every page. Answers with what came back, and with what each page wrote into the database."""
    client, answers, written = Client(raise_request_exception=False), {}, {}
    client.force_login(user)
    client.get("/")  # notes, once a day, that this member was here
    for page in sorted(set(plain_pages())):
        found = set()

        def watch(execute, sql, params, many, context, found=found):
            found.update(WRITES.findall(sql))
            return execute(sql, params, many, context)

        with connection.execute_wrapper(watch):
            answers[page] = client.get(page)
        if found - FINE:
            written[page] = found - FINE
    return answers, written


@pytest.mark.parametrize("who", ["account", "applicant", "member"])
def test_no_page_shows_an_error_or_changes_anything(world, monkeypatch, who):
    monkeypatch.setattr("apps.core.decorators.checked_recently", lambda request: True)  # it has its own test
    if who == "account":  # they typed in their email and the code, and nothing else yet
        user = User.objects.create_user("new@x.org")
    elif who == "applicant":
        user = make_member("someone@x.org", "Someone", verified=False).user
    else:  # somebody with a workplace of their own, who speaks for it
        user = one_person_unit("a-workplace", "someone@x.org")[1].user
    answers, written = visit(user)
    assert len(answers) > 100
    assert [page for page, r in answers.items() if r.status_code >= 500] == []
    assert written == {}  # only pressing a button may change something
    if who == "account":
        for page in ("/units/me/hours/", "/units/open/", "/me/", "/work/", "/offer/", "/sell/", "/me/world/"):
            assert answers[page].status_code == 302 and answers[page]["Location"] == "/join/", page
        assert all(answers[page].status_code == 200 for page in ("/", "/join/", "/market/", "/accounts/email/"))


def test_whoever_is_led_to_joining_is_told_why(world, client):
    client.force_login(User.objects.create_user("new@x.org"))
    assert "First a few words about you." in client.get("/units/me/hours/", follow=True).content.decode()
    assert "First a few words about you." not in client.get("/join/").content.decode()
