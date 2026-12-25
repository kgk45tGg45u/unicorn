"""“Offer my work”: six small steps, kept until the last button is pressed (owner, 2026-12-25, P15.T33)."""

from decimal import Decimal

import pytest
from django.core import mail
from django.urls import reverse

from apps.catalogue import offering, services
from apps.catalogue.models import Item, Offer, OfferInput, WorkDraft
from apps.core import waiting
from apps.core.models import AuditEvent
from apps.market import services as market
from apps.members import services as members
from apps.members.models import Member
from apps.tickets.models import Notification
from apps.units import finding
from apps.units import services as units
from apps.units.models import Unit
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal

GARDEN = {"kind": "service", "name": "Garden help", "description": "I cut hedges and mow lawns."}
ALONE = {"unit_name": "Ada's garden help", "postcode": "04177", "town": "Leipzig"}
AT_THEIRS = {"booking": "ask", "place": "customer", "travel_h": "", "travel_m": "30"}
TWO_TO_FOUR = {"least_h": "2", "least_m": "0", "most_h": "4", "most_m": "0"}
BAGS = {"do": "add", "name": "Bin bags", "source": "buy_outside", "price": "0.50", "often": "each", "quantity": "2",
        "uom": "pc"}  # fmt: skip


def person(name="Ada", verified=True):
    return make_member(f"{name.lower()}@x.org", name, verified=verified)


def step(name):
    return reverse("catalogue:offer_step", args=[name])


def answer(client, name, data, then):
    r = client.post(step(name), data)
    assert r.status_code == 302, r.context["form"].errors if r.context else r.content.decode()[:500]
    assert r["Location"] == step(then), (name, r["Location"])


def walk(client, *needs, what=GARDEN, where=ALONE, how=AT_THEIRS, time=TWO_TO_FOUR):
    """All steps up to the last page."""
    answer(client, "what", what, "where")
    answer(client, "where", where, "how")
    answer(client, "how", how, "time")
    answer(client, "time", time, "needs")
    for need in needs:
        r = client.post(step("needs"), need)
        assert r.status_code == 302, r.context["form"].errors
    answer(client, "needs", {"do": "next"}, "look")


def workplaces():
    return Unit.objects.exclude(kind="coordination")


def publish(client, **data):
    """The last button. It says what is wrong when nothing was published."""
    r = client.post(step("look"), data)
    assert r.status_code == 302, [str(m) for m in r.context["messages"]]
    return r


def page(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code, r.get("Location"))
    return r.content.decode()


def test_a_new_person_walks_the_path_and_is_in_the_market(client):
    ada = person()
    client.force_login(ada.user)
    r = client.get(reverse("catalogue:offer_work"))
    assert r["Location"] == step("what")
    assert "What do you want to offer?" in page(client, step("what"))
    assert not WorkDraft.objects.exists()  # looking keeps nothing

    walk(client, BAGS, {"do": "add", "name": "Hedge trimmer", "source": "own_free"})
    assert not workplaces().exists() and not Offer.objects.exists() and not Item.objects.exists()
    text = page(client, step("look"))
    assert "Look at it, then publish" in text and "I cut hedges and mow lawns." in text and "a new workplace" in text
    assert "2 h to 4 h" in text.replace("\xa0", " ") and "Bin bags, Hedge trimmer" in text

    r = publish(client, insured="yes")
    offer = Offer.objects.get()
    assert r["Location"] == reverse("catalogue:offer_done", args=[offer.pk])
    assert "It is in the market" in page(client, r["Location"])
    unit = offer.unit
    assert (unit.name, unit.kind, unit.town, unit.postcode) == ("Ada's garden help", "service", "Leipzig", "04177")
    assert unit.insurance_confirmed and [w.member for w in units.workers(unit)] == [ada]
    assert offer.status == "active" and offer.is_job and offer.description == "I cut hedges and mow lawns."
    assert (offer.job_min_minutes, offer.job_max_minutes, offer.travel_minutes) == (120, 240, 30)
    bags, trimmer = offer.inputs.order_by("pk")
    assert (bags.source, bags.quantity_per_batch, bags.per_job) == ("buy_outside", 2, True)
    assert (trimmer.source, trimmer.provided_by) == ("own_free", ada)
    assert offer in market.search_offers(person("Bo"), "garden")
    assert not WorkDraft.objects.exists()  # published: nothing is kept twice
    assert AuditEvent.objects.filter(verb="work.offered").count() == 1


def test_the_price_on_the_last_page_is_the_price_in_the_market(client):
    ada, bo = person(), person("Bo")
    shop = units.open_unit(bo, {"name": "Rope shop", "kind": "production"})
    rope = services.create_item("Rope", "product", "m")
    made = services.create_offer(bo, shop, rope, batch_size=D(10), direct_minutes_per_batch=60)
    services.publish_offer(made, bo)
    services.recompute_values()
    client.force_login(ada.user)
    walk(
        client,
        {**BAGS, "often": "hour"},
        {"do": "add", "name": "rope", "source": "unicorn", "often": "each", "quantity": "5", "uom": "m"},
        {**BAGS, "name": "Saw", "price": "30", "often": "lasting", "lasts_for": "20", "quantity": "1"},
    )
    shown = offering.sketch(ada, WorkDraft.objects.get().answers).price
    publish(client)
    services.recompute_values()
    offer = Offer.objects.get(unit__name="Ada's garden help")
    assert offer.status == "active"
    assert (shown.total, shown.direct, shown.indirect) == (offer.value_total, offer.value_direct, offer.value_indirect)
    assert (shown.per_job, shown.euro_per_job) == (offer.value_per_job, offer.euro_per_job)
    assert shown.euro == offer.euro_content == D(1)
    assert shown.per_job == D(1) and shown.euro_per_job == D("1.5")  # half an hour on the way, half an hour of rope


def test_hf13_a_draft_before_verification_publishes_nothing(client):
    ada = person(verified=False)
    client.force_login(ada.user)
    assert "Prepare your work now" in page(client, "/")
    walk(client, BAGS)
    text = page(client, step("look"))
    assert "Only you can see this." in text and "as soon as you are a member" in text
    r = client.post(step("look"), {"insured": "no"}, follow=True)
    assert "as soon as you are a member" in r.content.decode()
    with pytest.raises(services.CatalogueError):
        offering.publish(ada)
    assert not workplaces().exists() and not Item.objects.exists() and not Offer.objects.exists()
    bo = person("Bo")
    assert not market.search_offers(bo, "garden")
    client.force_login(bo.user)
    assert not client.get(step("what")).context["form"]["name"].value()  # nobody else sees it
    client.force_login(ada.user)
    assert "Go on with your offer" in page(client, "/")

    Member.objects.filter(pk=ada.pk).update(status="member")
    ada.refresh_from_db()
    for hook in members.VERIFIED_HOOKS:
        hook(ada)
    note = Notification.objects.filter(member=ada, url=reverse("catalogue:offer_work")).get()
    assert "is ready" in note.text and any("Garden help" in m.body for m in mail.outbox)
    assert "is ready" in page(client, "/") and "is ready" not in page(client, reverse("market:index"))
    publish(client, insured="no")
    assert Offer.objects.get().status == "active"


def test_the_workplace_one_has_is_used_by_default(client):
    ada = person()
    unit = units.open_unit(ada, {"name": "Green hands", "kind": "service"})
    client.force_login(ada.user)
    answer(client, "what", GARDEN, "where")
    form = client.get(step("where")).context["form"]
    assert form["where"].value() == str(unit.pk) and form["reason"].label  # another one needs a reason
    r = client.post(step("where"), {**ALONE, "where": "new"})
    assert "Please choose a reason." in r.content.decode()
    answer(client, "where", {"where": unit.pk}, "how")
    answer(client, "how", AT_THEIRS, "time")
    answer(client, "time", TWO_TO_FOUR, "needs")
    answer(client, "needs", {"do": "next"}, "look")
    assert "Two last questions" not in page(client, step("look"))  # asked when the workplace was opened
    publish(client)
    assert workplaces().get() == unit and Offer.objects.get().unit == unit

    # once more the same: it says so, and nothing is made twice
    walk(client, where={"where": unit.pk})
    r = client.post(step("look"), {})
    assert "Green hands offers Garden help already" in r.content.decode()
    assert Offer.objects.count() == 1 and WorkDraft.objects.exists()


def test_a_second_workplace_with_a_reason(client):
    ada = person()
    units.open_unit(ada, {"name": "Green hands", "kind": "service"})
    client.force_login(ada.user)
    walk(client, where={**ALONE, "where": "new", "reason": "town"})
    publish(client)
    assert Unit.objects.get(name="Ada's garden help").second_reason == "town"


def test_help_that_is_free_for_everyone_gets_its_own_workplace_without_a_question(client):
    ada = person()
    units.open_unit(ada, {"name": "Green hands", "kind": "service"})
    client.force_login(ada.user)
    answer(client, "what", {"kind": "free", "name": "Visits", "description": ""}, "where")
    form = client.get(step("where")).context["form"]
    assert "where" not in form.fields and "reason" not in form.fields  # free work and paid work do not mix
    walk(
        client, what={"kind": "free", "name": "Visits", "description": ""}, where={**ALONE, "unit_name": "Ada's visits"}
    )
    assert "Free for everyone" in page(client, step("look"))
    publish(client)
    unit = Unit.objects.get(name="Ada's visits")
    assert unit.kind == "social" and unit.second_reason == "free" and Offer.objects.get().unit == unit


def test_a_problem_on_publishing_leaves_nothing_half_made(client, monkeypatch):
    ada = person()
    client.force_login(ada.user)
    walk(client, BAGS)
    r = client.post(step("look"), {"licence": "medical"})  # HF-17: nobody has shown such a licence
    assert "licence" in r.content.decode()
    assert not workplaces().exists() and not Item.objects.exists() and WorkDraft.objects.exists()

    def refuse(*args, **kwargs):
        raise services.RecipeBlocked(["Something is wrong with the bags."])

    monkeypatch.setattr(services, "publish_offer", refuse)
    r = client.post(step("look"), {})
    assert "Something is wrong with the bags." in r.content.decode()
    assert not (workplaces().exists() or Item.objects.exists() or Offer.objects.exists() or OfferInput.objects.exists())
    assert WorkDraft.objects.get().answers["name"] == "Garden help"  # the answers stay


def test_the_steps_come_in_order_and_can_be_changed(client):
    ada = person()
    client.force_login(ada.user)
    assert client.get(step("look"))["Location"] == step("what")  # nothing is answered yet
    assert client.get(step("nonsense")).status_code == 404
    r = client.post(step("what"), {"kind": "service", "name": ""})
    assert "Please give it a name." in r.content.decode() and not WorkDraft.objects.exists()
    walk(client)
    assert "You have begun with “Garden help”." in page(client, reverse("catalogue:offer_work"))
    # another name changes the name of the workplace that was made up from it
    answer(client, "what", {**GARDEN, "name": "Tree care"}, "look")
    draft = WorkDraft.objects.get()
    assert draft.answers["unit_name"] == "Ada's tree care"
    # set dates instead of an hourly job: only the times are asked again
    answer(client, "how", {"booking": "sessions", "place": "unit"}, "time")
    answer(client, "time", {"duration_h": "1", "duration_m": "30", "people": "8"}, "look")
    # something that is made instead of done: everything after it is asked again
    answer(client, "what", {"kind": "product", "name": "Jam", "description": ""}, "where")


def test_the_hours_must_make_sense(client):
    ada = person()
    client.force_login(ada.user)
    answer(client, "what", GARDEN, "where")
    answer(client, "where", ALONE, "how")
    answer(client, "how", AT_THEIRS, "time")
    r = client.post(step("time"), {"least_h": "4", "least_m": "0", "most_h": "2", "most_m": "0"})
    assert "This is shorter than the time above." in r.content.decode()
    r = client.post(step("time"), {"least_h": "a lot", "least_m": "0", "most_h": "", "most_m": "0"})
    assert "Please write the hours as a number" in r.content.decode()
    r = client.post(step("time"), {"least_h": "1,5", "least_m": "0", "most_h": "30", "most_m": "0"})
    assert "That is too long." in r.content.decode()
    answer(client, "time", {"least_h": "1,5", "least_m": "0", "most_h": "3", "most_m": "15"}, "needs")
    answers = WorkDraft.objects.get().answers
    assert (answers["least"], answers["most"]) == (90, 195)


def test_a_product_with_its_things(client):
    ada = person()
    client.force_login(ada.user)
    answer(client, "what", {"kind": "product", "name": "Rye bread", "description": ""}, "where")
    assert "mode" in client.get(step("where")).context["form"].fields
    answer(client, "where", {**ALONE, "unit_name": "Ada's rye bread", "mode": "continuous"}, "how")
    answer(client, "how", {"uom": "pc", "keeps": "5"}, "time")
    assert "<span>pieces</span>" in page(client, step("time"))
    answer(
        client, "time", {"go": "20", "work_h": "3", "work_m": "0", "days": "1", "setup_h": "", "setup_m": "30"}, "needs"
    )
    r = client.post(
        step("needs"), {"do": "add", "name": "Flour", "source": "unicorn", "often": "each", "quantity": "10"}
    )
    assert "Nobody in Unicorn makes this now." in r.content.decode()
    r = client.post(step("needs"), {"do": "add", "name": "Flour", "source": "buy_outside", "often": "each"})
    assert "Please write what it costs, about." in r.content.decode()
    flour = {"do": "add", "name": "Flour", "source": "buy_outside", "often": "each", "quantity": "10", "uom": "kg",
             "price": "1.20"}  # fmt: skip
    client.post(step("needs"), flour)
    text = page(client, step("needs"))
    assert "Flour" in text and "10 kilograms for each go" in text and "Bought in a shop for 1.20 euros" in text
    # change it, then take it away
    assert 'value="Flour"' in page(client, step("needs") + "?change=0")
    client.post(step("needs"), {**flour, "index": "0", "quantity": "12"})
    assert WorkDraft.objects.get().answers["needs"][0]["quantity"] == "12"
    client.post(step("needs"), {"do": "remove", "index": "0"})
    assert WorkDraft.objects.get().answers["needs"] == []
    client.post(step("needs"), flour)
    answer(client, "needs", {"do": "next"}, "look")
    publish(client)
    offer = Offer.objects.get()
    assert (offer.batch_size, offer.direct_minutes_per_batch, offer.setup_minutes, offer.cycle_days) == (20, 180, 30, 1)
    assert offer.item.shelf_life_days == 5 and offer.unit.mode == "continuous" and offer.unit.kind == "production"
    assert offer.inputs.get().quantity_per_batch == 10


def test_i_can_make_this_brings_the_name_and_its_measure(client):
    ada = person()
    salt = services.get_or_create_placeholder("Salt", "kg", None)
    client.force_login(ada.user)
    r = client.get(reverse("catalogue:offer_work") + f"?item={salt.pk}")
    assert r["Location"] == f"{step('what')}?item={salt.pk}"
    form = client.get(r["Location"]).context["form"]
    assert (form["name"].value(), form["kind"].value()) == ("Salt", "product")
    r = client.post(r["Location"], {"kind": "product", "name": "Salt", "description": ""})
    assert WorkDraft.objects.get().answers["item"] == salt.pk
    answer(client, "where", {**ALONE, "unit_name": "Salt works"}, "how")
    assert client.get(step("how")).context["form"].fields["uom"].choices == [("kg", "kilogram")]
    answer(client, "how", {"uom": "kg", "keeps": ""}, "time")
    answer(client, "time", {"go": "50", "work_h": "5", "work_m": "0", "days": "3"}, "needs")
    answer(client, "needs", {"do": "next"}, "look")
    publish(client)
    assert Offer.objects.get().item == salt
    salt.refresh_from_db()
    assert salt.status == "active"  # somebody makes it now


def test_the_unit_page_leads_to_the_path_and_the_old_addresses_too(client):
    ada, bo = person(), person("Bo")
    unit = units.open_unit(ada, {"name": "Green hands", "kind": "service"})
    client.force_login(ada.user)
    link = f"{reverse('catalogue:offer_work')}?unit={unit.slug}"
    assert link in page(client, reverse("units:unit", args=[unit.slug]))
    assert client.get(reverse("catalogue:offer_start", args=[unit.slug]))["Location"] == link
    r = client.get(link, follow=True)
    client.post(r.request["PATH_INFO"] + "?" + r.request["QUERY_STRING"], GARDEN)
    assert WorkDraft.objects.get().answers["where"] == unit.pk
    client.force_login(bo.user)
    assert link not in page(client, reverse("units:unit", args=[unit.slug]))
    client.post(f"{step('what')}?unit={unit.slug}", GARDEN)
    assert "where" not in WorkDraft.objects.get(member=bo).answers  # not Bo's workplace
    walk_on = {**GARDEN, "name": "Spam"}
    client.post(step("what"), walk_on)
    client.post(step("where"), {**ALONE, "where": unit.pk})  # there is no such question for Bo
    assert offering.workplace(bo, WorkDraft.objects.get(member=bo).answers) is None


def test_somebody_who_came_for_something_else_can_begin_again(client):
    ada = person()
    salt = services.get_or_create_placeholder("Salt", "kg", None)
    client.force_login(ada.user)
    walk(client)
    text = page(client, reverse("catalogue:offer_work") + f"?item={salt.pk}")
    assert "All questions are answered." in text and "Offer Salt" in text
    r = client.post(reverse("catalogue:offer_again"), {"item": salt.pk})
    assert r["Location"] == f"{step('what')}?item={salt.pk}" and not WorkDraft.objects.exists()
    client.post(step("what"), GARDEN)
    r = client.post(reverse("catalogue:offer_again"), {"stop": "1"})
    assert r["Location"] == "/" and not WorkDraft.objects.exists()


def test_people_who_do_the_same_work_are_shown_before_a_new_workplace(client):
    bo, ada = person("Bo"), person(verified=False)
    unit = units.open_unit(bo, {"name": "Hedge team", "kind": "service"})
    finding.post(bo, unit, "Garden work", people=2)
    client.force_login(ada.user)
    answer(client, "what", GARDEN, "where")
    text = page(client, step("where"))
    assert "Or work together with others?" in text and "Hedge team" in text and "as soon as you are a member" in text
    assert reverse("units:open") not in text  # only members can open one


def test_several_people_open_a_workplace_and_go_on_with_the_offer(client):
    ada = person()
    client.force_login(ada.user)
    answer(client, "what", GARDEN, "where")
    r = client.post(reverse("units:open"), {"name": "Hedge team", "kind": "service", "mode": "on_order"})
    assert r["Location"] == step("how")
    assert WorkDraft.objects.get().answers["where"] == Unit.objects.get(name="Hedge team").pk


def test_the_home_page_leads_to_the_next_question(client):
    ada = person()
    client.force_login(ada.user)
    assert f'href="{reverse("catalogue:offer_work")}"' in page(client, "/")
    answer(client, "what", GARDEN, "where")
    row = next(w for w in waiting.for_member(ada) if "Garden help" in w.title)
    assert row.title.startswith("Go on") and row.url == reverse("catalogue:offer_work")
    assert not [w for w in waiting.for_member(person("Bo")) if "Garden help" in w.title]


def test_only_people_known_to_unicorn_get_here(client):
    for url in (reverse("catalogue:offer_work"), step("what")):
        assert client.get(url)["Location"].startswith(reverse("account_login"))
    from apps.members.models import User

    client.force_login(User.objects.create_user(email="new@x.org"))
    assert client.get(step("what"))["Location"] == reverse("members:join_about")
    former = person("Former")
    Member.objects.filter(pk=former.pk).update(status="former")
    client.force_login(former.user)
    assert client.get(reverse("catalogue:offer_work"))["Location"] == "/"


def test_the_search_fills_in_names_that_exist(client):
    ada = person()
    unit = units.open_unit(ada, {"name": "Rope shop", "kind": "production"})
    rope = services.create_item("Rope", "product", "m")
    services.publish_offer(services.create_offer(ada, unit, rope, batch_size=D(1), direct_minutes_per_batch=6), ada)
    services.create_item("Rope lessons", "service", "h")
    url = reverse("catalogue:item_search")
    text = client.get(url, {"name": "rope"}).content.decode()
    assert 'data-pick="Rope" data-uom="m" data-made="1"' in text and 'data-pick="Rope lessons" data-uom="h">' in text
    text = client.get(url, {"name": "rope", "kind": "free"}).content.decode()
    assert "Rope lessons" in text and 'data-pick="Rope"' not in text
    assert client.get(url, {"name": ""}).content.decode().strip() == ""


def test_what_an_offer_needs_uses_the_same_questions(client):
    ada, bo = person(), person("Bo")
    unit = units.open_unit(ada, {"name": "Green hands", "kind": "service"})
    units.decide_join(units.request_to_join(unit, bo), ada, True)
    item = services.item_for_offer(ada, unit, "Garden help", "service", per_hour=True)
    offer = services.create_offer(
        ada, unit, item, booking_mode="ask", duration_minutes=60, capacity=1, job_min_minutes=60, job_max_minutes=120
    )
    client.force_login(ada.user)
    recipe, add = reverse("catalogue:recipe", args=[offer.pk]), reverse("catalogue:add_input", args=[offer.pk])
    text = page(client, f"{recipe}?add=1")
    assert "Who has it?" in text and "For every hour of work" in text
    client.post(add, {"name": "Ladder", "source": "own_free", "provided_by": bo.pk})
    r = client.post(add, {"name": "Petrol", "source": "buy_outside", "often": "hour", "quantity": "0,5", "uom": "l"})
    assert "Please write what it costs, about." in r.content.decode()
    client.post(add, {"name": "Petrol", "source": "buy_outside", "often": "hour", "quantity": "0.5", "uom": "l",
                      "price": "1.80"})  # fmt: skip
    ladder, petrol = offer.inputs.order_by("pk")
    assert ladder.provided_by == bo and not petrol.per_job and petrol.quantity_per_batch == D("0.5")
    text = page(client, recipe)
    assert "Bo has it" in text and "0.5 litres for each hour" in text
    text = page(client, f"{recipe}?change={petrol.pk}")
    assert 'value="Petrol"' in text and 'value="hour" checked' in text
    change = reverse("catalogue:change_input", args=[petrol.pk])
    client.post(change, {"name": "Petrol", "source": "buy_outside", "often": "hour", "quantity": "0.7", "uom": "l",
                         "price": "1.90"})  # fmt: skip
    petrol.refresh_from_db()  # only its numbers are new: the row stays
    assert (petrol.quantity_per_batch, petrol.euro_price_estimate) == (D("0.7"), D("1.9"))
    client.post(change, {"name": "Petrol", "source": "own_free", "provided_by": ada.pk})
    row = offer.inputs.exclude(pk=ladder.pk).get()
    assert row.pk != petrol.pk and row.source == "own_free" and row.provided_by == ada
    assert client.post(reverse("catalogue:publish", args=[offer.pk]))["Location"] == reverse(
        "catalogue:offer_done", args=[offer.pk]
    )


def test_deleting_an_account_removes_what_was_being_prepared(client):
    ada = person()
    client.force_login(ada.user)
    client.post(step("what"), GARDEN)
    members.erase_traces(ada)
    assert not WorkDraft.objects.exists()
