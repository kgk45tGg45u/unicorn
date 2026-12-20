"""Adding a service or product from the unit page (P15.T20): a unit reaches the market through its offers."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.catalogue import services
from apps.catalogue.models import Item, Offer
from apps.market import services as market
from apps.units import services as units
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal


def it_unit(member):
    return units.open_unit(member, {"name": "Byte Help", "kind": "service", "mode": "on_order"})


def test_a_worker_adds_a_service_with_inputs_and_finds_it_in_the_market(client):
    me, other = make_member(), make_member("b@x.org", "Bo")
    unit = it_unit(me)
    shop = units.open_unit(other, {"name": "Stick Shop", "kind": "production", "mode": "on_order"})
    stick = services.create_item("USB stick", "product", "pc")
    made = services.create_offer(other, shop, stick, batch_size=D(10), direct_minutes_per_batch=60)
    services.publish_offer(made, other)
    client.force_login(me.user)

    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert "not in the market yet" in page and reverse("catalogue:offer_start", args=[unit.slug]) in page

    r = client.post(
        reverse("catalogue:offer_start", args=[unit.slug]),
        {"name": "Computer help at home", "kind": "service", "description": "Setting up and repairing computers"},
    )
    item = Item.objects.get(name="Computer help at home")
    assert item.kind == "service" and item.uom_id == "service" and item.description.startswith("Setting up")
    assert r.status_code == 302 and r["Location"].endswith(f"?item={item.pk}")

    r = client.post(r["Location"], {"item": item.pk, "duration_minutes": 60, "capacity": 1, "place": "customer"})
    offer = Offer.objects.get(unit=unit, item=item)
    assert r.status_code == 302 and r["Location"] == reverse("catalogue:recipe", args=[offer.pk])
    page = client.get(r["Location"]).content.decode()
    assert "what does it need?" in page and "Buy it from outside" in page

    client.post(
        reverse("catalogue:add_input", args=[offer.pk]),
        {"name": "Cleaning cloth", "uom": "pc", "quantity": "1", "source": "buy_outside", "euro_price_estimate": "2"},
    )
    client.post(
        reverse("catalogue:add_input", args=[offer.pk]),
        {"name": "USB stick", "uom": "pc", "quantity": "1", "source": "unicorn"},
    )
    assert offer.inputs.count() == 2
    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert "Not in the market yet: finish what it needs and publish it." in page

    services.publish_offer(offer, me)  # the button asks for a recent sign-in first (sensitive action)
    offer.refresh_from_db()
    assert offer.status == "active"
    assert offer in market.search_offers(me, "computer help")
    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert "not in the market yet" not in page


def test_someone_outside_the_unit_cannot_add_offers(client):
    me, stranger = make_member(), make_member("s@x.org", "Sam")
    unit = it_unit(me)
    client.force_login(stranger.user)
    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert reverse("catalogue:offer_start", args=[unit.slug]) not in page
    r = client.post(reverse("catalogue:offer_start", args=[unit.slug]), {"name": "Spam", "kind": "service"})
    assert r.status_code == 302 and not Item.objects.filter(name="Spam").exists()
    with pytest.raises(services.CatalogueError):
        services.item_for_offer(stranger, unit, "Spam", "service")


def test_an_existing_item_is_used_again_and_a_clash_of_kinds_is_refused():
    me = make_member()
    unit = it_unit(me)
    first = services.item_for_offer(me, unit, "Bread", "product", "pc")
    assert services.item_for_offer(me, unit, "  bread ", "product", "pc") == first
    with pytest.raises(services.CatalogueError):
        services.item_for_offer(me, unit, "", "service")
    assert services.item_for_offer(me, unit, "Bread", "service").kind == "service"  # another measure: no clash


def test_the_search_offers_existing_items_as_links(client):
    me = make_member()
    unit = it_unit(me)
    item = services.create_item("Website setup", "service", "service")
    client.force_login(me.user)
    r = client.get(reverse("catalogue:item_search"), {"name": "website", "for_unit": unit.slug})
    assert f"{reverse('catalogue:offer_new', args=[unit.slug])}?item={item.pk}" in r.content.decode()


def test_i_can_make_this_carries_the_item_through_the_unit_form(client):
    me = make_member()
    salt = services.get_or_create_placeholder("Salt", "kg", None)
    client.force_login(me.user)
    page = client.get(reverse("units:open") + f"?item={salt.pk}").content.decode()
    assert "Salt" in page and f'value="{salt.pk}"' in page
    r = client.post(
        reverse("units:open"),
        {"name": "Salt Works", "kind": "production", "mode": "on_order", "item": salt.pk},
    )
    assert r.status_code == 302 and r["Location"] == reverse("catalogue:offer_new", args=["salt-works"]) + (
        f"?item={salt.pk}"
    )
