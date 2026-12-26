"""The pages about topics in everyday words, with the main thing first (P15.T35)."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.members.models import PrivateFile
from apps.tickets import flags, services
from apps.tickets.models import Comment, Ticket
from apps.units.models import UnitMembership

from .conftest import CHECK, answer, make_member, make_unit, open_seats, pool

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def just_logged_in(monkeypatch):
    """The extra check with a code has its own test (apps/members/tests/test_sensitive.py)."""
    monkeypatch.setattr("apps.core.decorators.checked_recently", lambda request: True)


def page(client, path, data=None):
    response = client.post(path, data, follow=True) if data is not None else client.get(path)
    assert response.status_code == 200, path
    return re.sub(r"\s+", " ", response.content.decode())


def test_what_do_you_want_to_do_shows_the_everyday_things_first(client):
    client.force_login(make_member().user)
    first, _summary, more = page(client, "/tickets/new/").partition("Show more: decide something together")
    for words in ("Ask a question", "Share an idea", "Make a complaint", "Get help with a disagreement"):
        assert words in first and words not in more, words
    for words in ("Ask all members", "Make a list of tasks", "Close a workplace", "Change a basic rule"):
        assert words in more and words not in first, words
    assert 'href="/plan/propose/"' in more  # the page that really puts a suggestion into the plan


def test_the_newest_topics_come_first(client):
    ada = make_member("ada@x.org", "Ada")
    for title in ("The first one", "The second one", "The third one"):
        services.create_ticket("question", ada, title)
    client.force_login(ada.user)
    for path in ("/tickets/", "/tickets/?tab=all", "/tickets/?tab=search&q=one"):
        said = page(client, path)
        assert said.index("The third one") < said.index("The second one") < said.index("The first one"), path


def test_a_question_is_asked_with_an_example_and_answered(client):
    ada, bo = make_member("ada@x.org", "Ada"), make_member("bo@x.org", "Bo")
    client.force_login(ada.user)
    form = page(client, "/tickets/new/question/")
    assert "What do you want to know?" in form and "For example: Who can repair a sewing machine?" in form
    assert "small question" not in form  # nobody decides about a question, so nobody is tested
    assert "Please write in a few words what it is." in page(client, "/tickets/new/question/", {"title": ""})
    asked = page(client, "/tickets/new/question/", {"title": "Who can repair a chair?"})
    ticket = Ticket.objects.get()
    assert "Nobody has answered yet." in asked and "Do you know the answer?" in asked

    client.force_login(bo.user)
    path = f"/tickets/{ticket.number}/"
    page(client, f"{path}comment/", {"body": "I can, on Friday."})
    said = Comment.objects.get()
    assert "Change it" in page(client, path)  # for 15 minutes, by whoever wrote it
    Comment.objects.update(created_at=timezone.now() - timedelta(minutes=20))
    assert "Change it" not in page(client, path)
    client.force_login(ada.user)
    page(client, f"/tickets/comments/{said.pk}/helpful/", {})
    assert "You said that this helps" in page(client, path)
    assert "1 answer" in page(client, "/tickets/")


def test_tasks_are_written_one_by_one_and_the_deciders_see_them(client):
    members = pool(8)
    client.force_login(members[0].user)
    data = {"title": "Clean the common room", "brief": "It is dusty."}
    missing = page(client, "/tickets/new/task_list/", data)
    assert "Please write at least one task." in missing and "It is dusty." in missing
    half = page(client, "/tickets/new/task_list/", {**data, "task1": "Wash the windows"})
    assert "Please say how long, in hours and minutes." in half and "Wash the windows" in half
    page(
        client,
        "/tickets/new/task_list/",
        {**data, "task1": "Wash the windows", "time1_h": "1", "time1_m": "30", "task2": "Sweep", "time2_m": "15",
         "tasks": "Water the plants | 10 | the can is outside"},
    )  # fmt: skip
    ticket = Ticket.objects.get()
    assert [(t["title"], t["minutes"]) for t in ticket.action_payload["tasks"]] == [
        ("Wash the windows", 90), ("Sweep", 15), ("Water the plants", 10),
    ]  # fmt: skip
    assert "Wash the windows (1 hour 30 minutes)" in ticket.brief_md
    assert "Water the plants (10 minutes): the can is outside" in ticket.brief_md
    assert ticket.check_choices[ticket.check_correct] == "3"  # Unicorn wrote the small question itself


def test_somebody_who_does_something_for_all_of_us(client):
    members = pool(8)
    client.force_login(members[0].user)
    data = {"title": "Sign the contract for the storeroom", "brief": "We need more room."}
    page(client, "/tickets/new/delegate/", {**data, "spend_limit_eur": "120", "may_sign": "on"})
    ticket = Ticket.objects.get()
    assert ticket.action_payload["powers"] == {"spend_limit_eur": 120.0, "may_sign": True, "may_represent": False}
    assert "up to 120 euros" in ticket.brief_md and "sign contracts for all of us" in ticket.brief_md
    assert "speak for all of us" not in ticket.brief_md
    assert ticket.check_choices[ticket.check_correct] == data["title"]
    own = {"check_question": "Which room?", "answer_0": "A storeroom", "answer_1": "A shop", "answer_2": "A garden"}
    again = page(client, "/tickets/new/delegate/", {**data, **own})
    assert "Please say which answer is right." in again and "A storeroom" in again  # still there, to be finished
    page(client, "/tickets/new/delegate/", {**data, **own, "correct": "0"})
    assert Ticket.objects.first().check_question == "Which room?"


def test_the_workplace_somebody_works_at_is_chosen_already(client):
    ada = make_member("ada@x.org", "Ada")
    other, mine = make_unit("a-bakery"), make_unit("my-garden")
    UnitMembership.objects.create(unit=mine, member=ada, joined_at=timezone.now())
    client.force_login(ada.user)
    form = page(client, "/tickets/new/close_unit/")
    assert re.search(rf'<option value="{mine.pk}" selected>', form)
    assert form.index(f'<option value="{mine.pk}"') < form.index(f'<option value="{other.pk}"')
    missing = page(client, "/tickets/new/close_unit/", {"title": "We move"})
    assert "Please choose the workplace." in missing and "We move" in missing


def test_whoever_was_chosen_reads_answers_and_is_told_what_counts(client):
    members = pool(8)
    ticket = services.create_ticket("delegate", members[0], "A room", brief="We need a room.", check=CHECK)
    seat = open_seats(ticket)[0]
    client.force_login(seat.member.user)
    topic = page(client, f"/tickets/{ticket.number}/")
    assert "You were chosen to look at this" in topic and f'href="/seat/{seat.pk}/"' in topic
    assert "4 members chosen at random look at it. All of them have to say yes." in topic
    first = page(client, f"/seat/{seat.pk}/")
    assert "First a small question" in first and "If you say no" not in first
    assert "We write down 30 minutes of work for you." in first
    wrong = page(client, f"/seat/{seat.pk}/", {"choice": str((CHECK["correct"] + 1) % 3)})
    assert "Please read this again: the first paragraph." in wrong
    then = page(client, f"/seat/{seat.pk}/", {"choice": str(CHECK["correct"])})
    assert "Now please say yes or no." in then and "Shall we do this?" in then and "First a small question" not in then
    short = page(client, f"/seat/{seat.pk}/vote/", {"vote": "no", "reason": "no"})
    assert "Please write why, in a few words" in short
    assert "You have answered. Thank you!" in page(client, f"/seat/{seat.pk}/vote/", {"vote": "yes"})


def test_only_the_deciders_reach_the_papers_of_somebody_who_needs_help(client):
    members = pool(8)
    author = members[0]
    paper = PrivateFile.objects.create(
        owner=author, kind="benefit_document", path="x", size=1, content_type="application/pdf"
    )
    ticket = services.create_ticket(
        "benefit_claim",
        author,
        "Help",
        brief="Rent",
        check=CHECK,
        action_payload={"claim_id": 1, "document_ids": [paper.pk]},
    )
    seat = open_seats(ticket)[0]
    client.force_login(seat.member.user)
    link = f'href="{reverse("members:private_file", args=[paper.pk])}"'
    assert link in page(client, f"/seat/{seat.pk}/")
    answer(seat, "yes")
    assert link not in page(client, f"/seat/{seat.pk}/")
    other = next(m for m in members if m != author and m not in {s.member for s in open_seats(ticket)})
    client.force_login(other.user)
    assert link not in page(client, f"/tickets/{ticket.number}/")


def test_the_member_whose_words_were_taken_away_reads_why(client):
    members = pool(8)
    topic = services.create_ticket("question", members[0], "How?")
    words = services.add_comment(topic, members[1], "Rude words")
    flags.flag(members[2], "comment", words.pk, "harassment", "It is rude")
    report = Ticket.objects.get(type="flag")
    for seat in open_seats(report):
        answer(seat, "yes")
    client.force_login(members[1].user)
    why = page(client, f"/tickets/{report.number}/")
    assert "Why it was taken away" in why and "It insults or threatens somebody: It is rude" in why
    assert "Ask them to look again" in why
    client.force_login(members[3].user)
    assert "Why it was taken away" not in page(client, f"/tickets/{report.number}/")


def test_the_other_side_of_a_disagreement_is_found_by_the_name_of_the_workplace(client):
    ada = make_member("ada@x.org", "Ada")
    unit = make_unit("mill-road-bakery")
    type(unit).objects.filter(pk=unit.pk).update(name="Bakery in Mill Road")
    client.force_login(ada.user)
    wrong = page(client, "/tickets/mediation/new/", {"other": "Nobody", "happened": "The bread was hard."})
    assert "We do not know this member number or workplace." in wrong and "The bread was hard." in wrong
    page(client, "/tickets/mediation/new/", {"other": "bakery in mill road", "happened": "The bread was hard."})
    assert Ticket.objects.get(type="mediation").action_payload["units"] == [unit.pk]
