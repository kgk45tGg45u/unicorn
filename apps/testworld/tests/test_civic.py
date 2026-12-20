"""P15.T15: fake people decide: seats, task lists, comments; people who vanished never answer."""

from datetime import timedelta

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.tasks.models import Task
from apps.testworld import civic, engine
from apps.testworld.models import Person, Step
from apps.testworld.tests.test_work import Sure, person
from apps.tickets import services as tickets
from apps.tickets.models import Comment, Seat
from apps.units.models import HoursEntry

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx(small_world):
    ctx = engine.Ctx(world=small_world, step=Step.objects.create(number=1, started_by="test"), rng=Sure())
    engine.start_world(ctx)  # as the first step does: new members can be drawn at once
    return ctx


def task_list(author):
    spec = civic.TASK_LISTS[0]
    title, brief, tasks, (question, answers, correct) = spec
    return tickets.create_ticket(
        "task_list",
        author.member,
        title,
        brief,
        brief=brief,
        check={"question": question, "choices": answers, "correct": correct, "hint": "the first sentence"},
        action_payload={"tasks": [{"title": t, "minutes": m, "description": ""} for t, m in tasks]},
    )


def test_random_confirmers_approve_a_task_list_and_the_tasks_are_done_and_paid(ctx):
    author = person(1, "civic")
    others = [person(n, "worker") for n in range(2, 7)]
    ticket = task_list(author)
    assert ticket.status == "confirming"
    for p in others:
        civic.answer_seats(ctx, p)
    ticket.refresh_from_db()
    assert ticket.status in ("approved", "in_action"), ctx.step.log
    task = Task.objects.filter(ticket=ticket).order_by("pk").first()
    doer = others[0]
    civic.take_a_task(ctx, doer)
    task.refresh_from_db()
    assert task.status == "claimed" and task.claimed_by == doer.member
    with freeze_time(timezone.now() + timedelta(hours=11)):
        civic.finish_tasks(ctx, doer)
        civic.confirm_tasks(ctx, author)
    task.refresh_from_db()
    assert task.status == "confirmed"
    assert HoursEntry.objects.filter(member=doer.member, ref_type="task", status="paid").exists()
    assert ctx.step.total("error") == 0, ctx.step.log


def test_comments_and_helpful_marks(ctx):
    author, reader = person(1, "civic"), person(2, "civic")
    ticket = tickets.create_ticket("question", author.member, "How do I get my first UNIQ?", "Please explain.")
    civic.comment(ctx, reader)
    comment = Comment.objects.get(ticket=ticket)
    assert comment.author == reader.member
    civic.reply_on_own_tickets(ctx, author)
    assert Comment.objects.filter(ticket=ticket, author=author.member).exists()
    civic.helpful(ctx, author)
    assert comment.marks.filter(member=author.member).exists()


def test_people_who_vanished_never_answer_their_seat(small_world):
    small_world.target_size = 5
    small_world.save()
    engine.start_world(engine.Ctx(world=small_world, step=Step(number=0), rng=Sure()))
    author = person(1, "civic")
    gone = person(2, "vanisher")
    gone.notes["gone"] = True
    gone.save()
    for n in range(3, 6):
        person(n, "worker")
    ticket = task_list(author)
    seat = Seat.objects.get(confirmation__ticket=ticket, member=gone.member)
    for _i in range(3):
        engine.run_step()
    seat.refresh_from_db()
    assert seat.vote is None
    assert not engine.acts_now(
        engine.Ctx(world=small_world, step=Step.objects.first(), rng=Sure()), Person.objects.get(pk=gone.pk)
    )
