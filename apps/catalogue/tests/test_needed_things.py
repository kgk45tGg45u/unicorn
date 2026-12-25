"""Needed things that last, or are needed once a month or a year: their share in the price (P15.T29)."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.catalogue import services
from apps.catalogue.models import OfferInput
from apps.units import services as units
from apps.units.tests.conftest import make_member

from .test_jobs import job_offer

pytestmark = pytest.mark.django_db
D = Decimal


def published(offer, member):
    services.publish_offer(offer, member)
    services.recompute_values()
    offer.refresh_from_db()
    return offer


def cleaning_team():
    me = make_member()
    return me, units.open_unit(me, {"name": "Clean Team", "kind": "service"})


def test_the_shares_are_in_the_price_of_a_job():
    me, unit = cleaning_team()
    other = make_member("b@x.org", "Bo")
    shop = units.open_unit(other, {"name": "Soap Works", "kind": "production"})
    polish = services.create_item("Floor polish", "product", "pc")
    published(services.create_offer(other, shop, polish, batch_size=D(10), direct_minutes_per_batch=600), other)

    offer = job_offer(me, unit, place="unit", travel_minutes=0)
    add = services.add_input
    add(
        me,
        offer,
        "Brush",
        "pc",
        1,
        "buy_outside",
        euro_price_estimate=D(10),
        per_job=True,
        rhythm="lasting",
        lasts_for=20,
    )
    add(
        me,
        offer,
        "Insurance",
        "pc",
        1,
        "buy_outside",
        euro_price_estimate=D(120),
        per_job=True,
        rhythm="year",
        lasts_for=60,
    )
    add(me, offer, "Floor polish", "pc", 1, "unicorn", rhythm="lasting", lasts_for=50)  # one lasts for 50 hours of work
    add(me, offer, "Phone", "pc", 1, "buy_outside", euro_price_estimate=D(15), rhythm="month", lasts_for=60)
    preview = services.preview(offer)
    published(offer, me)
    assert offer.value_total == D("1.0200")  # an hour of work + 1 hour of polish / 50
    assert offer.euro_content == D("0.2500")  # €15 a month / 60 hours
    assert offer.value_per_job == 0 and offer.euro_per_job == D("2.5000")  # €10 / 20 jobs + €120 / 60 jobs
    assert (preview.total, preview.euro, preview.euro_per_job) == (D("1.0200"), D("0.2500"), D("2.5000"))


def test_the_shares_are_in_the_price_of_a_session_and_of_a_batch():
    me, unit = cleaning_team()
    course = services.create_item("Yoga hour", "service", "service")
    offer = services.create_offer(me, unit, course, duration_minutes=60, capacity=10)
    services.add_input(
        me, offer, "Room rent", "pc", 1, "buy_outside", euro_price_estimate=D(100), rhythm="month", lasts_for=20
    )
    published(offer, me)
    assert offer.euro_content == D("0.5000")  # €100 a month / 20 sessions / 10 places

    baker = make_member("b@x.org", "Bo")
    bakery = units.open_unit(baker, {"name": "Bakery", "kind": "production"})
    bread = services.create_item("Bread", "product", "pc")
    offer = services.create_offer(baker, bakery, bread, batch_size=D(40), direct_minutes_per_batch=240)
    services.add_input(
        baker, offer, "Baking tray", "pc", 2, "buy_outside", euro_price_estimate=D(20), rhythm="lasting", lasts_for=100
    )
    published(offer, baker)
    assert offer.euro_content == D("0.0100")  # 2 × €20 / 100 batches / 40 loaves


def test_hf04_the_euros_of_a_lasting_thing_never_become_uniq():
    me, unit = cleaning_team()
    offer = job_offer(me, unit, place="unit", travel_minutes=0)
    row = services.add_input(
        me, offer, "Machine", "pc", 1, "buy_outside", euro_price_estimate=D(1000), rhythm="lasting", lasts_for=10
    )
    published(offer, me)
    assert offer.value_total == D("1.0000") and offer.value_per_job == 0 and offer.euro_content == D("100.0000")
    services.update_input(me, row, euro_price_estimate="5000")
    services.recompute_values()
    offer.refresh_from_db()
    assert offer.value_total == D("1.0000") and offer.euro_content == D("500.0000")


def test_the_plan_check_counts_the_euros_of_a_month():
    me, unit = cleaning_team()
    offer = job_offer(me, unit)
    add = services.add_input
    add(me, offer, "Phone", "pc", 1, "buy_outside", euro_price_estimate=D(15), rhythm="month", lasts_for=60)
    add(me, offer, "Insurance", "pc", 1, "buy_outside", euro_price_estimate=D(120), rhythm="year", lasts_for=60)
    add(me, offer, "Brush", "pc", 1, "buy_outside", euro_price_estimate=D(10), rhythm="lasting", lasts_for=20)
    assert services._euros_per_batch(offer) == D("25.50")  # 15 + 120 / 12 + 10 / 20


def test_a_thing_that_lasts_needs_to_say_for_how_much_work():
    me, unit = cleaning_team()
    offer = job_offer(me, unit)
    for bad in (None, "", "many", "0", "-3", "NaN", "1e20"):
        with pytest.raises(services.CatalogueError, match="how much work one Brush lasts"):
            services.add_input(
                me, offer, "Brush", "pc", 1, "buy_outside", euro_price_estimate=D(1), rhythm="lasting", lasts_for=bad
            )
    with pytest.raises(services.CatalogueError, match="in a month"):
        services.add_input(me, offer, "Phone", "pc", 1, "buy_outside", euro_price_estimate=D(1), rhythm="month")
    with pytest.raises(services.CatalogueError, match="how often"):
        services.add_input(me, offer, "Brush", "pc", 1, "buy_outside", rhythm="sometimes", lasts_for=3)
    # what somebody provides free costs nothing, so nobody is asked how long it lasts
    mine = services.add_input(me, offer, "My ladder", "pc", 1, "own_free", provided_by=me, rhythm="lasting")
    assert mine.rhythm == "" and mine.lasts_for is None
    OfferInput.objects.filter(pk=mine.pk).update(rhythm="year", source="buy_outside", euro_price_estimate=1)
    assert any("in a year" in p for p in services.validate_recipe(offer))


def test_the_recipe_page_takes_and_changes_the_numbers(client):
    me, unit = cleaning_team()
    offer = job_offer(me, unit)
    client.force_login(me.user)
    recipe = reverse("catalogue:recipe", args=[offer.pk])
    data = {"name": "Brush", "uom": "pc", "quantity": "1", "source": "buy_outside", "price": "10",
            "often": "lasting", "lasts_for": "20"}  # fmt: skip
    client.post(reverse("catalogue:add_input", args=[offer.pk]), data)
    row = offer.inputs.get()
    assert (row.rhythm, row.lasts_for, row.per_job) == ("lasting", D("20.00"), True)
    assert "lasts for about 20 jobs" in client.get(recipe).content.decode()
    change = reverse("catalogue:change_input", args=[row.pk])
    client.post(change, {**data, "lasts_for": "35"})
    row.refresh_from_db()
    assert row.lasts_for == D("35.00")
    page = client.post(change, {**data, "lasts_for": "a lot"}).content.decode()
    assert "Please write a number, for example 20." in page
    page = client.post(change, {**data, "lasts_for": ""}).content.decode()
    assert "Please make a guess, for example 20." in page
    client.post(change, {**data, "quantity": "x"})
    row.refresh_from_db()
    assert row.lasts_for == D("35.00") and row.quantity_per_batch == 1
    published(offer, me)
    assert "lasts for about 35 jobs" in client.get(reverse("catalogue:offer", args=[offer.pk])).content.decode()

    client.force_login(make_member("b@x.org", "Bo").user)
    assert client.post(change, {**data, "lasts_for": "1"}).status_code == 403


def test_amounts_are_written_as_people_say_them():
    from apps.catalogue import words
    from apps.catalogue.models import UnitOfMeasure

    measures = UnitOfMeasure.objects.in_bulk()
    assert words.amount(1, measures["pc"]) == "1 piece" and words.amount(D("20.0000"), measures["pc"]) == "20 pieces"
    assert words.amount(D("0.5"), measures["l"]) == "0.5 litres" and words.measure(measures["kg"]) == "kilograms"
    assert words.euros(D("30.00")) == "30 euros" and words.euros("0.5") == "0.50 euros" and words.euros(1) == "1 euro"
    me, unit = cleaning_team()
    offer = job_offer(me, unit)
    for name, uom, n, rhythm, for_, text in (
        ("Bin bag", "pc", 2, "", None, "2 for each job"),
        ("Soap", "l", D("0.5"), "", None, "0.5 litres for each job"),
        ("Brush", "pc", 1, "lasting", 20, "one lasts for about 20 jobs"),
        ("Cloth", "pc", 3, "lasting", 20, "3 last for about 20 jobs"),
        ("Phone plan", "pc", 1, "month", 8, "1 a month, for about 8 jobs"),
        ("Insurance", "pc", 1, "year", 90, "1 a year, for about 90 jobs"),
    ):
        row = services.add_input(me, offer, name, uom, n, "buy_outside", euro_price_estimate=1, per_job=True,
                                 rhythm=rhythm, lasts_for=for_)  # fmt: skip
        assert words.needed(row) == text, name
