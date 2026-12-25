"""The five places (P15.T31): on every page, with everything of the old menu one step behind them."""

from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import URLPattern, get_resolver, reverse

from apps.catalogue import services as catalogue
from apps.core import places
from apps.units import services as units
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def defaults_loaded(db):
    call_command("load_defaults", stdout=StringIO())


FIVE = ("core:home", "market:index", "core:work", "core:decide", "members:my_account")


def test_the_five_places_are_on_every_page(client):
    client.force_login(make_member().user)
    here = {
        "/": "core:home",
        reverse("market:needs"): "market:index",
        reverse("units:my_hours"): "core:work",
        reverse("units:list"): "core:work",
        reverse("tickets:list"): "core:decide",
        reverse("ledger:my_uniq"): "members:my_account",
        reverse("rules:index"): "core:decide",
    }
    for path, place in here.items():
        page = client.get(path).content.decode()
        for name in FIVE:
            assert f'<a href="{reverse(name)}"' in page, (path, name)
        assert page.count('aria-current="true"') == 1, path
        assert f'<a href="{reverse(place)}" aria-current="true">' in page, path


def test_a_page_leads_back_to_its_place_and_a_place_does_not(client):
    client.force_login(make_member().user)
    page = client.get(reverse("ledger:my_uniq")).content.decode()
    assert f'class="back-link" href="{reverse("members:my_account")}"' in page
    for name in FIVE:
        assert "back-link" not in client.get(reverse(name)).content.decode(), name


def test_visitors_see_no_member_links(client):
    for path in ("/", reverse("market:index"), reverse("core:decide"), reverse("core:everything")):
        page = client.get(path).content.decode()
        for name in ("units:my_hours", "market:my_orders", "core:work", "members:my_account", "ledger:my_uniq"):
            assert f'href="{reverse(name)}"' not in page, (path, name)
        assert f'href="{reverse("account_login")}"' in page and f'href="{reverse("market:index")}"' in page
        assert f'href="{reverse("account_signup")}"' in page


OLD_MENU = (  # every page the menu had before the five places (P15.T19)
    "market:index market:needs market:my_orders market:sell market:my_messages units:list units:open units:my_hours "
    "tasks:list members:portfolio members:my_account members:assist outside:seller tickets:list tickets:notifications "
    "votes:list plan:home bodies:index tradefund:public tradefund:become_holder tradefund:pay_list "
    "tradefund:purchase_list tradefund:benefits tradefund:donate ledger:open_books ledger:my_uniq macro:on_track "
    "catalogue:io_table rules:index account_logout"
).split()


def test_every_page_of_the_old_menu_is_on_everything(client):
    client.force_login(make_member().user)
    page = client.get(reverse("core:everything")).content.decode()
    for name in OLD_MENU:
        assert f'href="{reverse(name)}"' in page, name


NOT_FOR_THE_LIST = {
    "core:everything": "the list itself",
    "core:healthz": "for the uptime check",
    "core:offline": "shown by the browser",
    "core:sw": "for the browser",
    "core:security_txt": "for security researchers",
    "members:join_about": "a step of joining; the home page leads there",
    "members:join_private": "a step of joining",
    "members:mediator_toggle": "a button on Me",
    "members:notify_toggle": "a button on Me",
    "members:offer_contact": "a button on Me",
    "members:suggest_toggle": "a button on Me",
    "members:assist_start": "a button on its page",
    "members:assist_stop": "a button in the yellow bar",
    "privacy:request_export": "a button on Me",
    "units:timer": "a button on Enter my hours",
    "tickets:flag": "opened from the thing that is reported",
    "catalogue:item_search": "part of a form",
    "catalogue:offer_again": "a button on Offer my work",
    "ledger:open_books_csv": "a download on the open books",
    "ledger:fingerprints_json": "a download on the open books",
    "ledger:my_uniq_csv": "a download on My UNIQ",
    "catalogue:io_offers_csv": "a download",
    "catalogue:io_inputs_csv": "a download",
    "catalogue:io_tools_csv": "a download",
    "macro:snapshots_csv": "a download",
    "macro:forecast_data_csv": "a download",
}


def pages_without_numbers():
    """The names of all pages whose address needs no number or name, so that a link can lead there."""

    def walk(patterns, space="", args=False):
        for p in patterns:
            needs = args or bool(p.pattern.converters) or "(?P" in str(p.pattern)
            if isinstance(p, URLPattern):
                if not needs and p.name:
                    yield space + p.name
            else:
                yield from walk(p.url_patterns, f"{space}{p.namespace}:" if p.namespace else space, needs)

    own = {name for name in walk(get_resolver().url_patterns)}
    return {n for n in own if not n.startswith(("admin:", "operators:", "testworld:", "account_", "mfa_"))}


def test_no_page_is_lost():
    """A new page is put in apps/core/places.py, or it says here why nobody has to look for it."""
    known = {p.name for p in places.PAGES} | {name for _title, name, _icon in places.PLACES.values()}
    assert pages_without_numbers() - known - set(NOT_FOR_THE_LIST) == set()
    assert not set(NOT_FOR_THE_LIST) & known


def test_everything_can_be_searched_also_with_the_words_of_the_book(client):
    client.force_login(make_member().user)
    page = client.get(reverse("core:everything"), {"q": "retirement"}).content.decode()
    assert reverse("ledger:retirement") in page and f'href="{reverse("market:needs")}"' not in page
    assert "Save for later" in page
    page = client.get(reverse("core:everything"), {"q": "zzz"}).content.decode()
    assert "Nothing was found" in page


def test_each_page_on_the_list_says_what_it_is_for():
    for p in places.PAGES:
        assert str(p.title).strip() and str(p.line).strip().endswith((".", "?")), p.name
        assert p.who in ("all", "member", "verified", "helper", "founder"), p.name


def test_my_units_come_first_and_say_when_they_are_not_in_the_market(client):
    member = make_member()
    unit = units.open_unit(member, {"name": "Byte Help", "kind": "service", "mode": "on_order"})
    other = units.open_unit(make_member("b@x.org", "Bo"), {"name": "Aaa Bakery", "kind": "production"})
    client.force_login(member.user)
    page = client.get(reverse("units:list")).content.decode()
    assert page.index("Byte Help") < page.index("Aaa Bakery")  # mine first, though later in the alphabet
    assert "Nothing in the market yet" in page and reverse("market:work", args=[unit.slug]) in page
    item = catalogue.create_item("Computer help", "service", "service")
    offer = catalogue.create_offer(member, unit, item, duration_minutes=60, capacity=1)
    catalogue.publish_offer(offer, member)
    page = client.get(reverse("units:list")).content.decode()
    assert "1 offer in the market" in page and "Nothing in the market yet" not in page
    home = client.get("/").content.decode()
    assert "Byte Help" in home and other.name not in home
