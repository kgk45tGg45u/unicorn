"""How fake people take part in decisions (P15.T15): seats, tickets, comments, petitions, votes, flags, tasks.

Everyone who is drawn answers their seat, if they are active: careful people read the brief and answer the check
question right, lazy ones guess, and people who vanished never answer, so their seats are replaced. Ticket people
open tickets, discuss, sign petitions and vote; anyone may take a task from an approved task list and is paid for it
as coordination work.
"""

from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext as _

from . import texts
from .engine import chance, who

OPEN_STATUSES = ("open", "confirming", "panel", "petition", "referendum", "in_action")

TASK_LISTS = [
    (
        "Organise the first repair day",
        "A repair day needs a room, an invitation and people who set up.",
        [
            ("Find a room for the repair day", 60),
            ("Write and send the invitation", 45),
            ("Set up tables and tools", 120),
        ],
        ("What does the repair day need?", ["A room, an invitation and people who set up", "A new unit", "Euros"], 0),
    ),
    (
        "A welcome guide for new members",
        "New members get lost in the first week. A short guide in plain words would help them.",
        [("Write the welcome guide", 180), ("Try the guide with two new members", 60)],
        ("Who is the guide for?", ["The councils", "New members", "Outside customers"], 1),
    ),
    (
        "A map of our units",
        "Members want to see what is near them. Someone collects the places and draws a simple map.",
        [("Collect the units' areas", 90), ("Draw the map", 120)],
        ("What should the map show?", ["Prices", "Holders", "Where the units are"], 2),
    ),
    (
        "Flyers for the neighbourhood",
        "More people should hear of Unicorn. A flyer, handed out at markets, tells them how to join.",
        [("Design the flyer", 90), ("Hand out flyers at the market", 120)],
        ("Where are the flyers handed out?", ["At markets", "By email", "In the app"], 0),
    ),
]


def duties(ctx, person):
    """What waits for this person in decisions: a seat, a task to finish or confirm, an open vote, answers."""
    answer_seats(ctx, person)
    finish_tasks(ctx, person)
    confirm_tasks(ctx, person)
    vote_in_referendums(ctx, person)
    reply_on_own_tickets(ctx, person)


def initiative(ctx, person, keen):
    """Ticket people open tickets, discuss, sign petitions and take tasks; others do it now and then."""
    rng = ctx.rng
    if chance(ctx, 0.12 * keen):
        open_ticket(ctx, person)
    if chance(ctx, 0.5 * keen):
        comment(ctx, person)
    if chance(ctx, 0.2 * keen):
        helpful(ctx, person)
    if chance(ctx, 0.3 * keen):
        petitions(ctx, person)
    if chance(ctx, 0.25 * keen + 0.05):
        take_a_task(ctx, person)
    if chance(ctx, 0.02 * keen) and rng.random() < 0.5:
        report_something(ctx, person)


# --- Seats ---


def _yes_share(ticket, person):
    if person.lazy:
        return 0.95  # says yes to almost anything
    return {"flag": 0.6, "hours_review": 0.8, "parameter_change": 0.7}.get(ticket.type, 0.85)


def answer_seats(ctx, person):
    from apps.tickets import confirm
    from apps.tickets import services as tickets

    member = person.member
    for seat in tickets.my_open_seats(member)[:3]:
        if person.lazy and chance(ctx, 0.5):
            continue  # another day; the deadline may pass and the seat be given to someone else
        ticket = seat.confirmation.ticket
        if confirm.seat_state(seat) not in ("check", "vote"):
            continue  # the round is over (a finding of the test world: such seats are still listed as open)
        ctx.act(person, "open_seat", lambda seat=seat: confirm.open_seat(seat))
        seat.refresh_from_db()
        if not seat.check_passed:
            choices = max(1, len(ticket.check_choices or []))
            careful = not person.lazy and chance(ctx, 0.95)
            choice = ticket.check_correct if careful else ctx.rng.randrange(choices)
            right = ctx.act(
                person,
                "check_question",
                lambda seat=seat, choice=choice: confirm.answer_check(seat, choice),
                ok=lambda r, ticket=ticket: (
                    (
                        _("%(who)s read the brief of %(number)s and answered the check question right.")
                        if r
                        else _("%(who)s answered the check question of %(number)s wrongly.")
                    )
                    % {"who": who(person), "number": ticket.number}
                ),
                what=_("answer a check question"),
            )
            if not right:
                continue
        vote = "yes" if chance(ctx, _yes_share(ticket, person)) else "no"
        reason = texts.say(texts.NO_REASONS if vote == "no" else texts.YES_REASONS, ctx.rng, person.lazy)
        applicants = (ticket.action_payload or {}).get("applicants") or []
        ranking = ctx.rng.sample(applicants, len(applicants)) if vote == "yes" and len(applicants) > 1 else None
        ctx.act(
            person,
            "confirm_vote",
            lambda seat=seat, vote=vote, reason=reason, ranking=ranking: confirm.cast(
                seat, vote, reason, ranking=ranking
            ),
            ok=_("%(who)s said %(vote)s to %(number)s '%(title)s'.")
            % {"who": who(person), "vote": vote, "number": ticket.number, "title": ticket.title},
            what=_("vote as a random confirmer"),
        )


# --- Tickets and comments ---


def _task_list_ticket(ctx, person):
    title, brief, tasks, (question, answers, correct) = ctx.rng.choice(TASK_LISTS)
    return {
        "type": "task_list",
        "title": title,
        "body": brief,
        "brief": brief,
        "check": {"question": question, "choices": answers, "correct": correct, "hint": _("the first sentence")},
        "action_payload": {"tasks": [{"title": t, "minutes": m, "description": ""} for t, m in tasks]},
    }


def open_ticket(ctx, person):
    from apps.tickets import services as tickets

    rng = ctx.rng
    kind = rng.choice(
        ["question"] * 7 + ["idea"] * 5 + ["complaint"] * 3 + ["plan_proposal"] * 2 + ["poll", "task_list"] * 2
    )
    if kind == "task_list":
        spec = _task_list_ticket(ctx, person)
    else:
        source = {
            "question": texts.QUESTIONS,
            "idea": texts.IDEAS,
            "complaint": texts.COMPLAINTS,
            "plan_proposal": texts.PLAN_PROPOSALS,
            "poll": texts.POLLS,
        }[kind]
        title, body = rng.choice(source)
        if person.lazy:
            title, body = texts.sloppy(title, rng), rng.choice([texts.sloppy(body, rng), "", "see title"])
        spec = {"type": kind, "title": title, "body": body}
    ticket = ctx.act(
        person,
        "open_ticket",
        lambda: tickets.create_ticket(
            spec["type"],
            person.member,
            spec["title"],
            spec["body"],
            brief=spec.get("brief", ""),
            check=spec.get("check"),
            action_payload=spec.get("action_payload"),
        ),
        ok=lambda t: (
            _("%(who)s opened %(number)s: '%(title)s' (%(kind)s).")
            % {"who": who(person), "number": t.number, "title": t.title, "kind": t.type_label}
        ),
        what=_("open a ticket"),
    )
    if ticket is not None:
        person.notes.setdefault("tickets", []).append(ticket.pk)
        person.notes["tickets"] = person.notes["tickets"][-20:]


def comment(ctx, person):
    from apps.tickets import services as tickets
    from apps.tickets.models import Ticket

    member, rng = person.member, ctx.rng
    recent = list(
        Ticket.objects.filter(status__in=OPEN_STATUSES)
        .exclude(author=member)
        .exclude(type="mediation")
        .order_by("-pk")[:25]
    )
    if not recent:
        return
    ticket = rng.choice(recent)
    pool = rng.choice(
        [texts.COMMENTS_AGREE] * 4
        + [texts.COMMENTS_DISAGREE] * 2
        + [texts.COMMENTS_ASK] * 2
        + [texts.COMMENTS_OFF_TOPIC]
    )
    body = texts.say(pool, rng, person.lazy)
    ctx.act(
        person,
        "comment",
        lambda: tickets.add_comment(ticket, member, body),
        ok=_('%(who)s commented on %(number)s: "%(body)s"')
        % {"who": who(person), "number": ticket.number, "body": body},
        what=_("write a comment"),
    )


def helpful(ctx, person):
    from apps.tickets import services as tickets
    from apps.tickets.models import Comment

    member = person.member
    comments = list(Comment.objects.exclude(author=member).exclude(marks__member=member).order_by("-pk")[:20])
    if not comments:
        return
    chosen = ctx.rng.choice(comments)
    ctx.act(
        person,
        "helpful",
        lambda: tickets.mark_helpful(chosen, member),
        ok=_("%(who)s marked a comment on %(number)s as helpful.")
        % {"who": who(person), "number": chosen.ticket.number},
        what=_("mark a comment as helpful"),
    )


def reply_on_own_tickets(ctx, person):
    """An author answers when others commented on their ticket."""
    from apps.tickets import services as tickets
    from apps.tickets.models import Comment

    member = person.member
    seen = person.notes.get("seen_comment", 0)
    new = Comment.objects.filter(ticket__author=member, pk__gt=seen).exclude(author=member).order_by("pk")
    last = new.last()
    if last is None:
        return
    person.notes["seen_comment"] = last.pk
    if person.lazy or not chance(ctx, 0.5):
        return
    body = texts.say(texts.ANSWERS, ctx.rng)
    ctx.act(
        person,
        "comment",
        lambda: tickets.add_comment(last.ticket, member, body, parent=last),
        ok=_('%(who)s answered on %(number)s: "%(body)s"')
        % {"who": who(person), "number": last.ticket.number, "body": body},
        what=_("answer a comment"),
    )


def report_something(ctx, person):
    """Now and then someone reports an offer that looks wrong to them."""
    from apps.catalogue.models import Offer
    from apps.tickets import flags

    member = person.member
    offers = list(Offer.objects.filter(status="active").exclude(unit__memberships__member=member).order_by("-pk")[:30])
    if not offers:
        return
    offer = ctx.rng.choice(offers)
    reason = ctx.rng.choice(["wrong_data", "other"])
    text = ctx.rng.choice(texts.COMPLAINTS)[1]
    ctx.act(
        person,
        "report",
        lambda: flags.flag(member, "offer", offer.pk, reason, text),
        ok=_("%(who)s reported the offer '%(item)s' (%(reason)s).")
        % {"who": who(person), "item": offer.item.name, "reason": reason},
        what=_("report an offer"),
    )


# --- Petitions and votes ---


def petitions(ctx, person):
    from apps.tickets.models import Ticket
    from apps.votes import services as votes
    from apps.votes.models import Petition

    member = person.member
    petition = (
        Petition.objects.filter(status="open", closes_at__gt=timezone.now())
        .exclude(signatures__member=member)
        .order_by("pk")
        .first()
    )
    if petition is not None:
        ctx.act(
            person,
            "sign_petition",
            lambda: votes.sign(petition, member),
            ok=_("%(who)s signed the petition '%(question)s'.") % {"who": who(person), "question": petition.question},
            what=_("sign a petition"),
        )
        return
    request = Ticket.objects.filter(type="referendum_request", status="open").exclude(petitions__status="open").first()
    if request is not None and chance(ctx, 0.5):
        ctx.act(
            person,
            "open_petition",
            lambda: votes.open_petition(request, member),
            ok=_("%(who)s started a petition for %(number)s.") % {"who": who(person), "number": request.number},
            what=_("start a petition"),
        )


def vote_in_referendums(ctx, person):
    from apps.votes import services as votes
    from apps.votes.models import Referendum

    member = person.member
    if not chance(ctx, 0.3 if person.lazy else 0.6):
        return
    for referendum in (
        Referendum.objects.filter(status="open", closes_at__gt=timezone.now())
        .exclude(voters__member=member)
        .order_by("pk")[:2]
    ):
        if member.verified_at and member.verified_at > referendum.opens_at:
            continue  # this vote opened before the person was verified: the page says so
        if referendum.method == "yes_no":
            choice = ctx.rng.choice(["yes"] * 6 + ["no"] * 3 + ["abstain"])
        else:
            choice = ctx.rng.sample(list(referendum.options), len(referendum.options))
        ctx.act(
            person,
            "referendum_vote",
            lambda referendum=referendum, choice=choice: votes.cast(referendum, member, choice),
            ok=_("%(who)s voted in '%(question)s'.") % {"who": who(person), "question": referendum.question},
            what=_("vote in a referendum"),
        )


# --- Tasks from approved task lists ---


def take_a_task(ctx, person):
    from apps.tasks import services as tasks
    from apps.tasks.models import Task

    member = person.member
    if Task.objects.filter(claimed_by=member, status="claimed").exists():
        return
    task = Task.objects.filter(status="open").exclude(ticket__author=member).order_by("pk").first()
    if task is None:
        return
    ctx.act(
        person,
        "take_task",
        lambda: tasks.claim(task, member),
        ok=_("%(who)s took the task '%(title)s'.") % {"who": who(person), "title": task.title},
        what=_("take a task"),
    )


def finish_tasks(ctx, person):
    from apps.tasks import services as tasks
    from apps.tasks.models import Task

    member = person.member
    now = timezone.now()
    for task in Task.objects.filter(claimed_by=member, status="claimed", claimed_at__lte=now - timedelta(hours=10))[:2]:
        if person.lazy and chance(ctx, 0.6):
            continue  # later, or never: the task becomes free again after a week
        evidence = ctx.rng.choice([_("Done, see the photos in the chat."), _("Finished on Saturday."), _("Done.")])
        ctx.act(
            person,
            "finish_task",
            lambda task=task, evidence=evidence: tasks.mark_done(task, member, evidence),
            ok=_("%(who)s finished the task '%(title)s'.") % {"who": who(person), "title": task.title},
            what=_("finish a task"),
        )
    for task in Task.objects.filter(
        claimed_by=member, status="done", check_ticket__isnull=True, done_at__lte=now - timedelta(days=2)
    )[:1]:
        ctx.act(
            person,
            "task_check",
            lambda task=task: tasks.request_random_check(task),
            ok=_("%(who)s asked a random member to confirm the task '%(title)s'.")
            % {"who": who(person), "title": task.title},
            what=_("ask for a check of a task"),
        )


def confirm_tasks(ctx, person):
    """The author of a task list confirms the tasks that are done; the work is paid as coordination hours."""
    from apps.tasks import services as tasks
    from apps.tasks.models import Task

    member = person.member
    for task in Task.objects.filter(ticket__author=member, status="done").exclude(claimed_by=member)[:3]:
        if person.lazy and chance(ctx, 0.5):
            continue
        ctx.act(
            person,
            "confirm_task",
            lambda task=task: tasks.confirm(task, member),
            ok=_("%(who)s confirmed the task '%(title)s'; it is paid.") % {"who": who(person), "title": task.title},
            what=_("confirm a task"),
        )
