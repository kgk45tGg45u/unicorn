"""A unit reaches the market through its offers (P15.T20); how they are made: test_offer_my_work.py (P15.T33)."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.catalogue import services
from apps.market import services as market
from apps.units import services as units
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal
ALONE = "Nobody can find you in the market yet"


def it_unit(member):
    return units.open_unit(member, {"name": "Byte Help", "kind": "service", "mode": "on_order"})


def test_an_offer_that_is_not_published_yet_is_finished_from_the_unit_page(client):
    me, other = make_member(), make_member("b@x.org", "Bo")
    unit = it_unit(me)
    shop = units.open_unit(other, {"name": "Stick Shop", "kind": "production", "mode": "on_order"})
    stick = services.create_item("USB stick", "product", "pc")
    made = services.create_offer(other, shop, stick, batch_size=D(10), direct_minutes_per_batch=60)
    services.publish_offer(made, other)
    client.force_login(me.user)

    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert ALONE in page and f"{reverse('catalogue:offer_work')}?unit={unit.slug}" in page

    item = services.item_for_offer(me, unit, "Computer help at home", "service")
    offer = services.create_offer(me, unit, item, duration_minutes=60, capacity=1, place="customer")
    recipe = reverse("catalogue:recipe", args=[offer.pk])
    page = client.get(f"{recipe}?add=1").content.decode()
    assert "what do you need for it?" in page and "It has to be bought in a shop" in page
    add = reverse("catalogue:add_input", args=[offer.pk])
    client.post(
        add, {"name": "Cleaning cloth", "source": "buy_outside", "often": "each", "quantity": "1", "price": "2"}
    )
    client.post(add, {"name": "USB stick", "source": "unicorn", "often": "each", "quantity": "1", "uom": "pc"})
    assert offer.inputs.count() == 2
    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    change = reverse("catalogue:offer_change", args=[offer.pk])
    assert "Not in the market yet" in page and "Go on" in page and change in page
    assert recipe in client.get(change).content.decode()  # what it needs is one of the answers there

    client.post(reverse("catalogue:publish", args=[offer.pk]))
    offer.refresh_from_db()
    assert offer.status == "active"
    assert offer in market.search_offers(me, "computer help")
    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert ALONE not in page and "Not in the market yet" not in page


def test_someone_outside_the_unit_cannot_add_offers():
    me, stranger = make_member(), make_member("s@x.org", "Sam")
    unit = it_unit(me)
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


def test_two_offers_of_the_same_thing_keep_their_own_words(client):
    me, other = make_member(), make_member("b@x.org", "Bo")
    pages = []
    for who, name, words in ((me, "Byte Help", "I come to you."), (other, "Bit Help", "You bring it to me.")):
        unit = units.open_unit(who, {"name": name, "kind": "service"})
        item = services.item_for_offer(who, unit, "Computer help", "service")
        offer = services.create_offer(who, unit, item, duration_minutes=60, capacity=1, description=words)
        services.publish_offer(offer, who)
        pages.append(client.get(reverse("catalogue:offer", args=[offer.pk])).content.decode())
    assert "I come to you." in pages[0] and "You bring it to me." not in pages[0]
    assert "You bring it to me." in pages[1] and "I come to you." not in pages[1]
