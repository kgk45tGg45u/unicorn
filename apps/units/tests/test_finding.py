"""Units look for people, units that fit somebody, and the reason for a second unit (owner, 2026-12-25, P15.T30)."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.catalogue import services as cat
from apps.logistics.models import PostcodePoint
from apps.members.models import Member, Skill
from apps.tickets.models import Notification
from apps.units import finding, services
from apps.units.models import JoinRequest, PeopleWanted, Unit

from .conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture(autouse=True)
def three_places():
    """Leipzig, a village 20 km away, and Munich."""
    for code, town, lat, lng in (
        ("04177", "Leipzig", "51.34", "12.32"),
        ("04420", "Markranstaedt", "51.30", "12.03"),
        ("80331", "Munich", "48.14", "11.57"),
    ):
        PostcodePoint.objects.create(country="DE", postcode=code, town=town, lat=D(lat), lng=D(lng))


def person(name, postcode="04177"):
    m = make_member(f"{name.lower()}@x.org", name)
    Member.objects.filter(pk=m.pk).update(postcode=postcode, country="DE")
    m.refresh_from_db()
    return m


def place(member, name, postcode="04177", kind="service"):
    unit = services.open_unit(
        member, {"name": name, "kind": kind, "postcode": postcode, "country": "DE", "reason": "town"}
    )
    point = PostcodePoint.objects.get(postcode=postcode)
    Unit.objects.filter(pk=unit.pk).update(lat=point.lat, lng=point.lng, town=point.town)
    unit.refresh_from_db()
    return unit


def makes(member, unit, name):
    item = cat.create_item(name, "product", "pc")
    offer = cat.create_offer(member, unit, item, batch_size=D(10), direct_minutes_per_batch=60)
    cat.publish_offer(offer, member)
    return item


# --- "We are looking for people" ---


def test_hf13_hf20_only_the_people_of_a_unit_look_for_others():
    ada, bo = person("Ada"), person("Bo")
    unit = place(ada, "Bakery", kind="production")
    posting = finding.post(ada, unit, "baking bread", people="2", hours_per_week="10", text=" early mornings ")
    assert (posting.people, posting.hours_per_week, posting.text, posting.still) == (2, 10, "early mornings", 2)
    with pytest.raises(services.UnitError):
        finding.post(bo, unit, "selling bread")
    with pytest.raises(services.UnitError):
        finding.stop(bo, posting)
    with pytest.raises(services.UnitError, match="already looking"):
        finding.post(ada, unit, "Baking Bread")
    for bad in (
        {"what": " "},
        {"what": "x", "people": 0},
        {"what": "x", "people": "many"},
        {"what": "x", "hours_per_week": 99},
    ):
        with pytest.raises(services.UnitError):
            finding.post(ada, unit, **bad)
    Member.objects.filter(pk=ada.pk).update(status=Member.APPLICANT)
    ada.refresh_from_db()
    with pytest.raises(services.UnitError):
        finding.post(ada, unit, "selling bread")
    assert finding.stop(Member.objects.get(pk=ada.pk), posting).status == "stopped"


def test_a_search_ends_when_enough_people_joined_and_they_are_told():
    ada, bo, cem, dana = person("Ada"), person("Bo"), person("Cem"), person("Dana")
    unit = place(ada, "Bakery", kind="production")
    posting = finding.post(ada, unit, "baking bread", people=2)
    request = services.request_to_join(unit, bo, "I bake at home", posting=posting)
    assert request.posting == posting
    assert Notification.objects.filter(member=ada, text__contains="Bo would like to work with you").count() == 1
    services.decide_join(request, ada, True)
    posting.refresh_from_db()
    assert (posting.found, posting.status, posting.still) == (1, "open", 1)
    told = Notification.objects.get(member=bo, text__contains="said yes")
    assert told.url == "/units/bakery/"
    # who asked without naming the search counts too, because it is the only one
    services.decide_join(services.request_to_join(unit, cem), bo, True)
    posting.refresh_from_db()
    assert (posting.found, posting.status) == (2, "found") and posting.closed_at
    services.decide_join(services.request_to_join(unit, dana), bo, False)
    assert Notification.objects.filter(member=dana, text__contains="cannot take you now").count() == 1
    posting.refresh_from_db()
    assert posting.found == 2


def test_the_list_puts_skills_first_then_the_near_ones():
    ada, bo, cem = person("Ada"), person("Bo"), person("Cem", "80331")
    near = finding.post(ada, place(ada, "Clean Team"), "cleaning flats")
    far = finding.post(cem, place(cem, "Munich Garden", "80331"), "gardening")
    old = finding.post(bo, place(bo, "Paused Place"), "sewing")
    Unit.objects.filter(pk=old.unit_id).update(status="paused")
    me = person("Eva")
    assert [p.pk for p in finding.postings_for(me)] == [near.pk, far.pk]
    Skill.objects.create(member=me, trade_name="Garden work")
    ordered = finding.postings_for(me)
    assert [p.pk for p in ordered] == [far.pk, near.pk] and ordered[0].fits and not ordered[0].near
    assert ordered[1].km == 0 and ordered[0].km > 300
    assert [p.mine for p in finding.postings_for(ada)] == [True, False]


# --- Units that fit somebody ---


def test_suggestions_put_units_looking_for_the_same_work_first():
    ada, bo, cem, me = person("Ada"), person("Bo", "04420"), person("Cem", "80331"), person("Eva")
    village = place(bo, "Village Bakery", "04420", kind="production")
    finding.post(bo, village, "bakery work and bread")
    city = place(ada, "City Bread", kind="production")
    bread = makes(ada, city, "Rye bread")
    munich = place(cem, "Munich Bread", "80331", kind="production")
    finding.post(cem, munich, "bread")
    makes(cem, munich, "Wheat bread")
    found = finding.suggest(me, "Bread rolls", "product")
    assert [s.unit for s in found] == [village, city]  # Munich is too far to bake together
    assert found[0].posting.what == "bakery work and bread" and found[0].km in range(15, 25)
    assert found[1].posting is None and found[1].items == ["Rye bread"]
    # the unit one already works in is no suggestion
    services.decide_join(services.request_to_join(village, me), bo, True)
    assert [s.unit for s in finding.suggest(me, "Bread rolls", "product")] == [city]
    assert [s.unit for s in finding.suggest(me, "", "product", item=bread)] == [city]
    assert finding.suggest(me, "", "product") == [] and finding.suggest(me, "work for people", "service") == []


def test_a_service_can_be_done_from_far_away():
    cem, me = person("Cem", "80331"), person("Eva")
    unit = place(cem, "Letters", "80331")
    finding.post(cem, unit, "Translating letters")
    makes(cem, place(cem, "Paper", "80331", kind="production"), "Letter paper")
    [s] = finding.suggest(me, "Translation", "service")
    assert s.unit == unit and not s.near and s.km > 300
    assert finding.suggest(me, "Garden help", "service") == []


def test_words_are_compared_by_their_beginnings():
    assert finding.stems("Gardening") & finding.stems("garden help")
    assert finding.stems("Bikes") == finding.stems("bike")
    assert finding.stems("Möbel, Müsli") == {"mobel", "musli"}
    assert not finding.stems("computer help") & finding.stems("help in the garden")
    assert finding.stems("ремонт") and finding.stems("") == set()


def test_without_coordinates_the_first_digits_of_the_postcode_decide():
    ada, me, far = person("Ada"), person("Eva", "04999"), person("Finn", "10115")
    unit = place(ada, "Clean Team")
    Unit.objects.filter(pk=unit.pk).update(lat=None, lng=None)
    unit.refresh_from_db()
    assert finding.kilometres(me, unit) is None and finding.is_near(me, unit) and not finding.is_near(far, unit)
    Unit.objects.filter(pk=unit.pk).update(country="AT")
    unit.refresh_from_db()
    assert not finding.is_near(me, unit) and not finding.is_near(None, unit)


# --- A second unit needs a reason ---


def test_a_second_unit_needs_a_reason_and_then_opens_at_once():
    ada = person("Ada")
    first = services.open_unit(ada, {"name": "Clean Team", "kind": "service"})
    assert first.second_reason == ""  # nobody asks for a first one
    with pytest.raises(services.UnitError, match="You work at Clean Team already"):
        services.open_unit(ada, {"name": "Bakery", "kind": "production"})
    with pytest.raises(services.UnitError, match="in a few words"):
        services.open_unit(ada, {"name": "Bakery", "kind": "production", "reason": "other", "reason_words": " "})
    with pytest.raises(services.UnitError):
        services.open_unit(ada, {"name": "Bakery", "kind": "production", "reason": "because"})
    second = services.open_unit(
        ada, {"name": "Bakery", "kind": "production", "reason": "other", "reason_words": "It needs its own oven."}
    )
    assert (second.status, second.second_reason, second.second_reason_words) == (
        "trial",
        "other",
        "It needs its own oven.",
    )
    from apps.core.models import AuditEvent

    event = AuditEvent.objects.get(verb="unit.opened", object_id=str(second.pk))
    assert event.data["second_because"] == "other" and "oven" not in str(event.data)  # no free text in the audit trail
    # a unit that is over does not count
    Unit.objects.update(status="closed")
    assert services.open_unit(ada, {"name": "New start", "kind": "service"}).second_reason == ""


# --- The pages ---


def test_the_pages_of_a_search(client):
    ada, bo = person("Ada"), person("Bo")
    unit = place(ada, "Bakery", kind="production")
    url = reverse("units:people", args=[unit.slug])
    client.force_login(ada.user)
    assert "For which work do you need people?" in client.get(url).content.decode()
    page = client.post(url, {"what": "", "people": "1"}).content.decode()
    assert "Please say for which work you need people." in page and not PeopleWanted.objects.exists()
    client.post(url, {"what": "baking bread", "people": "1", "hours_per_week": "10", "text": "early mornings"})
    posting = PeopleWanted.objects.get()
    assert "baking bread" in client.get(url).content.decode()

    client.force_login(bo.user)
    assert client.post(url, {"what": "mine", "people": "1"}).status_code == 302 and PeopleWanted.objects.count() == 1
    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert "1 person wanted" in page and "about 10 hours a week" in page and "I would like to do this" in page
    for name in ("units:list", "market:needs"):
        assert "baking bread" in client.get(reverse(name)).content.decode()
    client.post(reverse("units:join", args=[unit.slug]), {"posting": posting.pk})
    assert JoinRequest.objects.get().posting == posting
    page = client.get(reverse("units:unit", args=[unit.slug])).content.decode()
    assert "You asked to work here" in page and "I would like to do this" not in page
    stop = reverse("units:stop_looking", args=[posting.pk])
    client.post(stop)
    posting.refresh_from_db()
    assert posting.status == "open"  # not Bo's to stop
    client.force_login(ada.user)
    client.post(stop)
    posting.refresh_from_db()
    assert posting.status == "stopped"


def test_the_opening_page_shows_the_place_one_has_and_asks_for_the_reason(client):
    ada, bo = person("Ada"), person("Bo")
    bakery = place(bo, "Bakery", kind="production")
    bread = makes(bo, bakery, "Rye bread")
    client.force_login(ada.user)
    url = reverse("units:open")
    page = client.get(url).content.decode()
    assert "Do you work alone?" in page and reverse("catalogue:offer_work") in page
    assert "Why can this work not be done" not in page  # a first unit needs no reason
    # "I can make this": the path shows who makes it nearby (P15.T33)
    link = client.get(f"{url}?item={bread.pk}")["Location"]
    assert link == f"{reverse('catalogue:offer_work')}?item={bread.pk}"
    what = client.get(link)["Location"]
    where = client.post(what, {"kind": "product", "name": "Rye bread"})["Location"]
    page = client.get(where).content.decode()
    assert "Or work together with others?" in page and "Bakery" in page and "Makes Rye bread" in page
    client.post(reverse("catalogue:offer_again"), {"stop": "1"})
    data = {"name": "Clean Team", "kind": "service", "mode": "on_order"}
    client.post(url, data)
    page = client.get(url).content.decode()
    assert "Offer this at Clean Team" in page and "Why can this work not be done" in page
    page = client.post(url, {**data, "name": "Second"}).content.decode()
    assert "Please say why this work cannot be done there." in page
    r = client.post(url, {**data, "name": "Second", "reason": "town"})
    assert r.status_code == 302 and Unit.objects.get(name="Second").second_reason == "town"
    page = reverse("units:unit", args=["second"])
    assert "It is in another town" in client.get(page).content.decode()
    client.logout()
    assert "another town" not in client.get(page).content.decode()  # members only
