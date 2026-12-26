from datetime import timedelta

import pytest
from django.utils import timezone

from apps.members.models import Member
from apps.tickets import confirm, mediation
from apps.units.models import HoursEntry

from .conftest import CHECK, make_member, open_seats, pool

pytestmark = pytest.mark.django_db


def setup(mediators=5, others=20):
    people = pool(mediators + others)
    Member.objects.filter(pk__in=[m.pk for m in people[:mediators]]).update(is_mediator=True)
    a, b = make_member("a@x.org", "Ada"), make_member("b@x.org", "Bo")
    ticket = mediation.open_mediation(
        a, "A dispute", "We disagree", parties_members=[b], brief="The dispute.", check=CHECK
    )
    ticket.refresh_from_db()
    return people, a, b, ticket


def mediator_members(ticket):
    return list(mediation.mediators(ticket))


def test_three_mediators_are_drawn_from_the_volunteers_and_never_the_parties():
    people, a, b, ticket = setup()
    Member.objects.filter(pk__in=[a.pk, b.pk]).update(is_mediator=True, joined_at=timezone.now() - timedelta(days=300))
    ticket2 = mediation.open_mediation(a, "Again", "x", parties_members=[b], brief="b", check=CHECK)
    for t in (ticket, ticket2):
        ms = mediator_members(t)
        assert len(ms) == 3 and a not in ms and b not in ms
    assert all(m.is_mediator for m in mediator_members(ticket))
    assert ticket.status == "confirming" and "until" in ticket.status_note


def test_a_small_pool_draws_from_everyone_eligible():
    people, a, b, ticket = setup(mediators=1)
    ms = mediator_members(ticket)
    assert len(ms) == 3 and sum(m.is_mediator for m in ms) <= 1 and a not in ms


def test_an_agreement_closes_the_ticket_when_both_sides_confirm():
    people, a, b, ticket = setup()
    m = mediator_members(ticket)[0]
    mediation.post(ticket, m, "Let us talk")
    assert len(mediation.messages_for(ticket, a)) == 1 and mediation.messages_for(ticket, people[10]) == []
    mediation.propose_agreement(ticket, m, "Ada pays Bo a coffee.")
    mediation.confirm_agreement(ticket, a)
    ticket.refresh_from_db()
    assert ticket.status == "confirming"
    mediation.confirm_agreement(ticket, b)
    ticket.refresh_from_db()
    assert ticket.status == "done" and ticket.action_result["outcome"] == "agreement"


def test_only_the_parties_confirm():
    people, a, b, ticket = setup()
    m = mediator_members(ticket)[0]
    mediation.propose_agreement(ticket, m, "x")
    with pytest.raises(mediation.MediationError):
        mediation.confirm_agreement(ticket, people[15])


def test_no_agreement_starts_a_panel_that_reads_both_positions():
    people, a, b, ticket = setup()
    mediation.write_position(ticket, a, "I am right.")
    mediation.write_position(ticket, b, "No, I am.")
    mediation.no_agreement(ticket, mediator_members(ticket)[0])
    ticket.refresh_from_db()
    assert ticket.status == "panel" and len(open_seats(ticket, "panel")) == 12
    assert "I am right." in ticket.brief_md and "No, I am." in ticket.brief_md
    earlier = {m.pk for m in mediator_members(ticket)}
    assert not earlier & {s.member_id for s in open_seats(ticket, "panel")}


def test_a_position_has_at_most_300_words():
    people, a, b, ticket = setup()
    with pytest.raises(mediation.MediationError):
        mediation.write_position(ticket, a, "word " * 301)


def test_the_deadline_sends_the_matter_to_a_panel():
    people, a, b, ticket = setup()
    assert mediation.process_deadlines() == 0
    assert mediation.process_deadlines(now=timezone.now() + timedelta(days=15)) == 1  # one ticket, three seats
    ticket.refresh_from_db()
    assert ticket.status == "panel"
    assert mediation.process_deadlines(now=timezone.now() + timedelta(days=15)) == 0


def test_the_panel_decides_between_the_sides():
    from .conftest import answer

    people, a, b, ticket = setup()
    mediation.no_agreement(ticket, a)
    for s in open_seats(ticket, "panel")[:7]:
        answer(s, "yes")
    ticket.refresh_from_db()
    assert ticket.status == "done" and "the side that asked for help is right" in ticket.action_result["text"]


def test_mediator_time_is_paid_up_to_six_hours():
    people, a, b, ticket = setup()
    m = mediator_members(ticket)[0]
    entry = mediation.record_time(ticket, m, 240)
    assert entry.status == "paid" and HoursEntry.objects.filter(ref_type="mediation").count() == 1
    with pytest.raises(mediation.MediationError):
        mediation.record_time(ticket, m, 150)
    mediation.record_time(ticket, m, 120)
    with pytest.raises(mediation.MediationError):
        mediation.record_time(ticket, a, 10)


def test_mediators_are_not_replaced_by_the_seat_deadline_job():
    from apps.tickets import confirm

    people, a, b, ticket = setup()
    confirm.process_deadlines(now=timezone.now() + timedelta(days=30))
    assert len(mediator_members(ticket)) == 3


def test_a_member_can_volunteer_as_a_mediator_on_my_account(client):
    from django.urls import reverse

    m = make_member("m@x.org", "Mo")
    client.force_login(m.user)
    assert "Join the pool of mediators" in client.get(reverse("members:my_account")).content.decode()
    client.post(reverse("members:mediator_toggle"))
    m.refresh_from_db()
    assert m.is_mediator
    client.post(reverse("members:mediator_toggle"))
    m.refresh_from_db()
    assert not m.is_mediator


def test_the_mediation_pages_are_only_for_the_parties_and_mediators(client):
    from django.urls import reverse

    people, a, b, ticket = setup()
    outsider = people[15]
    client.force_login(outsider.user)
    assert client.get(reverse("tickets:mediation", args=[ticket.number])).status_code == 403
    client.force_login(a.user)
    assert client.get(reverse("tickets:mediation", args=[ticket.number])).status_code == 200
    client.post(reverse("tickets:mediation_action", args=[ticket.number, "post"]), {"body": "Hello"})
    assert ticket.mediation_messages.count() == 1


# --- The messages of the disagreement (owner, 2026-12-25, P15.T28) ---


def dispute_about_an_offer():
    """Cem wrote to Pia's unit about her offer, and later asks for help. Three mediators are drawn."""
    from apps.market import conversations
    from apps.market.tests.test_conversations import offer_of

    people = pool(25)
    Member.objects.filter(pk__in=[m.pk for m in people[:4]]).update(is_mediator=True)
    pia, cem = make_member("pia@x.org", "Pia"), make_member("cem@x.org", "Cem")
    offer = offer_of(pia)
    conversations.send(cem, offer=offer, text="You said two hours.")
    talk = conversations.conversation_for(cem, offer)
    ticket = mediation.ask_for_help(cem, "Nobody came on Saturday.", "A new day.", other_unit=offer.unit, offer=offer)
    ticket.refresh_from_db()
    return people, pia, cem, offer, talk, ticket


def test_mediators_read_the_messages_and_cannot_write(client):
    from django.urls import reverse

    from apps.core.models import AuditEvent
    from apps.market import conversations
    from apps.market.services import MarketError

    people, pia, cem, offer, talk, ticket = dispute_about_an_offer()
    helper = mediator_members(ticket)[0]
    url = reverse("market:conversation", args=[talk.pk])
    client.force_login(helper.user)
    page = client.get(reverse("tickets:mediation", args=[ticket.number])).content.decode()
    assert url in page
    page = client.get(url).content.decode()
    assert "You said two hours." in page and "<textarea" not in page
    assert AuditEvent.objects.filter(verb="conversation.read_by_mediator", actor_ref=helper.number).exists()
    assert client.post(url, {"text": "Hello"}).status_code == 404
    with pytest.raises(MarketError):
        conversations.send(helper, conversation=talk, text="Hello")
    assert talk.messages.count() == 1
    client.force_login(cem.user)  # both sides are told
    assert "can read the messages" in client.get(reverse("tickets:mediation", args=[ticket.number])).content.decode()
    assert "can read it too" in client.get(url).content.decode()


def test_nobody_else_reads_them_and_nobody_after_it_is_settled(client):
    from django.urls import reverse

    from apps.market import conversations

    people, pia, cem, offer, talk, ticket = dispute_about_an_offer()
    helpers = mediator_members(ticket)
    url = reverse("market:conversation", args=[talk.pk])
    other = next(m for m in people if m not in helpers)
    client.force_login(other.user)
    assert client.get(url).status_code == 404
    # a mediator of another disagreement does not see this one
    ann, bob = make_member("ann@x.org", "Ann"), make_member("bob@x.org", "Bob")
    second = mediation.ask_for_help(ann, "We disagree.", other_member=bob)
    for m in mediator_members(second):
        if m not in helpers:
            assert conversations.mediation_for(m, talk) is None
    # a helper who was replaced, and every helper once it is settled
    client.force_login(helpers[0].user)
    assert client.get(url).status_code == 200
    ticket.confirmations.get(round="mediation").seats.filter(member=helpers[1]).update(replaced=True)
    assert conversations.mediation_for(helpers[1], talk) is None
    mediation.propose_agreement(ticket, helpers[0], "A new day.")
    for side in (cem, pia):
        mediation.confirm_agreement(ticket, side)
    assert client.get(url).status_code == 404


def test_a_disagreement_opens_only_the_messages_it_is_about():
    from apps.catalogue import services as cat
    from apps.market import conversations
    from apps.market.tests.conftest import unit_for

    people, pia, cem, offer, talk, ticket = dispute_about_an_offer()
    helper = mediator_members(ticket)[0]
    item = cat.create_item("Printer repair", "service", "service")
    second = cat.create_offer(pia, offer.unit, item, duration_minutes=30, capacity=1)
    cat.publish_offer(second, pia)
    conversations.send(cem, offer=second, text="Another matter.")
    zoe = make_member("zoe@x.org", "Zoe")
    third = cat.create_offer(zoe, unit_for(zoe, "zoes", kind="service"), item, duration_minutes=30, capacity=1)
    cat.publish_offer(third, zoe)
    conversations.send(cem, offer=third, text="A third unit.")
    assert conversations.of_mediation(ticket) == [talk]  # the offer it names
    assert conversations.mediation_for(helper, conversations.conversation_for(cem, second)) is None
    ticket.action_payload = {k: v for k, v in ticket.action_payload.items() if k != "offer"}
    ticket.save(update_fields=["action_payload"])
    assert {c.offer_id for c in conversations.of_mediation(ticket)} == {offer.pk, second.pk}  # never the third unit's


def test_asking_for_help_needs_only_what_happened(client):
    from django.urls import reverse

    from apps.market.tests.test_conversations import offer_of
    from apps.tickets.models import Ticket

    pool(12)
    pia, cem = make_member("pia@x.org", "Pia"), make_member("cem@x.org", "Cem")
    offer = offer_of(pia)
    client.force_login(cem.user)
    page = client.get(reverse("tickets:mediation_new") + f"?offer={offer.pk}").content.decode()
    assert "Computer help" in page and "member number" not in page  # the other side is known
    r = client.post(reverse("tickets:mediation_new"), {"offer": offer.pk, "happened": "Nobody came."})
    ticket = Ticket.objects.get(type="mediation")
    assert r["Location"] == reverse("tickets:mediation", args=[ticket.number])
    assert ticket.action_payload["units"] == [offer.unit.pk] and ticket.action_payload["offer"] == offer.pk
    assert "Nobody came." in ticket.brief_md and ticket.check_choices[ticket.check_correct] == "Cem"
    client.post(reverse("tickets:mediation_new"), {"other": pia.number, "happened": "She was late."})
    assert Ticket.objects.filter(type="mediation").count() == 2
    client.post(reverse("tickets:mediation_new"), {"other": cem.number, "happened": "Me against me."})
    assert Ticket.objects.filter(type="mediation").count() == 2


# --- The way of a member who helps (P15.T38) ---


@pytest.fixture
def just_logged_in(monkeypatch):
    """The extra check with a code has its own test (apps/members/tests/test_sensitive.py)."""
    monkeypatch.setattr("apps.core.decorators.checked_recently", lambda request: True)


def test_who_helps_is_led_to_the_two_sides_and_never_asked_for_a_yes_or_a_no(client, just_logged_in):
    _people, _a, _b, ticket = setup()
    seat = open_seats(ticket, "mediation")[0]
    page = f"/tickets/{ticket.number}/mediation/"
    assert seat.member.notifications.get().url == page
    client.force_login(seat.member.user)
    response = client.get(f"/seat/{seat.pk}/")
    assert response.status_code == 302 and response.url == page
    assert client.get(page).status_code == 200
    client.post(f"/seat/{seat.pk}/vote/", {"vote": "no", "reason": "I do not think that this should go ahead."})
    ticket.refresh_from_db()
    seat.refresh_from_db()
    assert ticket.status == "confirming" and seat.vote is None  # one "no" would have ended the help at once
    with pytest.raises(confirm.SeatError):
        confirm.cast(seat, "yes")


def test_who_cannot_help_is_replaced_by_somebody_who_can(client):
    people, a, b, ticket = setup()
    seat = open_seats(ticket, "mediation")[0]
    client.force_login(seat.member.user)
    assert f"/seat/{seat.pk}/conflict/" in client.get(f"/tickets/{ticket.number}/mediation/").content.decode()
    client.post(f"/seat/{seat.pk}/conflict/")
    helpers = mediator_members(ticket)
    new = open_seats(ticket, "mediation")[-1]
    assert len(helpers) == 3 and seat.member not in helpers and new.member in helpers and new.member.is_mediator
    assert abs((new.deadline - seat.deadline).total_seconds()) < 60  # the time does not start again
    assert mediation.running_for(new.member).get() == ticket and not mediation.running_for(seat.member).exists()
    client.force_login(new.member.user)
    assert client.get(new.member.notifications.get().url).status_code == 200
    mediation.propose_agreement(ticket, new.member, "Ada pays Bo a coffee.")
    client.force_login(seat.member.user)
    assert client.get(f"/tickets/{ticket.number}/mediation/").status_code == 403
    assert client.get(f"/seat/{seat.pk}/").status_code == 302

    later = timezone.now() + timedelta(days=15)
    confirm.process_deadlines(now=later)  # whoever helps is never counted as a "no"
    ticket.refresh_from_db()
    assert ticket.status == "panel" and mediation.process_deadlines(now=later) == 0


def test_when_nobody_is_left_who_helps_others_decide():
    _people, _a, _b, ticket = setup(mediators=3, others=0)
    first, second, third = open_seats(ticket, "mediation")
    confirm.declare_conflict(first)
    confirm.declare_conflict(second)
    ticket.refresh_from_db()
    assert ticket.status == "confirming" and mediator_members(ticket) == [third.member]
    confirm.declare_conflict(third)
    ticket.refresh_from_db()
    assert ticket.status != "confirming"
