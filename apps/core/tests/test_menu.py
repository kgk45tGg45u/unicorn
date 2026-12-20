"""The menu in groups (P15.T19): units and my hours are in it, and visitors see only what they can use."""

from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.catalogue import services as catalogue
from apps.units import services as units
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def defaults_loaded(db):
    call_command("load_defaults", stdout=StringIO())


def test_the_menu_leads_to_units_and_my_hours(client):
    member = make_member()
    client.force_login(member.user)
    page = client.get("/").content.decode()
    for name in ("units:list", "units:my_hours", "units:open", "market:index", "market:my_orders", "tickets:list"):
        assert f'href="{reverse(name)}"' in page, name
    assert 'data-bs-toggle="dropdown"' in page  # grouped in drop-down menus


def test_visitors_see_no_member_links(client):
    page = client.get(reverse("market:index")).content.decode()
    assert f'href="{reverse("units:my_hours")}"' not in page
    assert f'href="{reverse("market:my_orders")}"' not in page
    assert f'href="{reverse("account_login")}"' in page and f'href="{reverse("market:index")}"' in page


def test_my_units_come_first_and_say_when_they_are_not_in_the_market(client):
    member = make_member()
    unit = units.open_unit(member, {"name": "Byte Help", "kind": "service", "mode": "on_order"})
    other = units.open_unit(make_member("b@x.org", "Bo"), {"name": "Aaa Bakery", "kind": "production"})
    client.force_login(member.user)
    page = client.get(reverse("units:list")).content.decode()
    assert page.index("Byte Help") < page.index("Aaa Bakery")  # mine first, though later in the alphabet
    assert "Not in the market yet" in page and reverse("market:work", args=[unit.slug]) in page
    item = catalogue.create_item("Computer help", "service", "service")
    offer = catalogue.create_offer(member, unit, item, duration_minutes=60, capacity=1)
    catalogue.publish_offer(offer, member)
    page = client.get(reverse("units:list")).content.decode()
    assert "1 offer in the market" in page and "Not in the market yet" not in page
    home = client.get("/").content.decode()
    assert "Byte Help" in home and other.name not in home
