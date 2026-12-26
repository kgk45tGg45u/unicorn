"""The confirmers' steps and the panel of 12 (docs/05 section 3).

All four confirmers must say yes (owner, 2026-11-21). One "no" starts a panel. A panel approves with 7 yes votes.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit
from apps.core.jobs import enqueue
from apps.core.notify import notify
from apps.core.words import on_day
from apps.members import services as member_services
from apps.rules.services import get_param

from . import draw as drawing
from . import services as ticket_services
from .models import Confirmation, Conflict, Seat

MIN_REASON = 20
MAX_WRONG = 2


class SeatError(ValueError):
    """A plain-words reason why a seat cannot do something."""


# --- Starting a round ---


def start_confirmers(ticket):
    """Draw the confirmers and wait for their answers."""
    if not drawing.eligible(ticket):
        ticket_services.set_status(ticket, "open", _("Nobody could be chosen to look at it yet. It is tried again."))
        return None
    hours = get_param("governance.units.post_check_days") * 24 if ticket.type == "post_check_unit" else None
    confirmation = drawing.draw(ticket, "confirmers", ticket_services.seat_count(ticket), deadline_hours=hours)
    ticket_services.set_status(ticket, "confirming", ticket.status_note)
    schedule_deadline_job()
    return confirmation


def schedule_deadline_job(delay_minutes=10):
    """Queue the next run of `tickets.seat_deadlines`. One job per ten-minute slot."""
    when = timezone.now() + timedelta(minutes=delay_minutes)
    slot = f"{when:%Y%m%d%H}{when.minute // 10}"
    return enqueue("tickets.seat_deadlines", {}, run_after=when, dedupe_key=f"tickets.seat_deadlines:{slot}")


def start_panel(ticket):
    if not drawing.eligible(ticket):
        _reject(ticket, _("There were not enough members to look at it again."))
        return None
    confirmation = drawing.draw(ticket, "panel", get_param("governance.panel.size"))
    ticket_services.set_status(ticket, "panel", ticket.status_note)
    audit.record("system", "ticket.panel_started", ticket)
    return confirmation


# --- A member's seat ---


def active_seats(root):
    """The seats that still count in this round: not replaced, in the round's draw or its replacements."""
    return list(Seat.objects.filter(confirmation__in=_family(root), replaced=False).select_related("member"))


def _family(root):
    return Confirmation.objects.filter(Q(pk=root.pk) | Q(parent=root))


def seat_state(seat) -> str:
    """What the seat can do now: check, vote or nothing."""
    if seat.replaced or seat.vote is not None:
        return "done"
    if seat.confirmation.root.status != "open":
        return "closed"
    if timezone.now() >= seat.deadline:
        return "late"
    return "vote" if seat.check_passed else "check"


def _need_yes_no(seat):
    """A mediator helps both sides to agree. A yes or a no is never asked of them, and would end the help at once."""
    if seat.confirmation.root.round == "mediation":
        raise SeatError(_("Nobody says yes or no here. Please help both sides to find a solution."))


def open_seat(seat):
    if seat.opened_at is None:
        seat.opened_at = timezone.now()
        seat.save(update_fields=["opened_at"])


def answer_check(seat, choice) -> bool:
    """Answer the check question. After two wrong answers the seat is replaced. Returns True when right."""
    with transaction.atomic():
        seat = Seat.objects.select_for_update().get(pk=seat.pk)
        _need_yes_no(seat)
        if seat_state(seat) != "check":
            raise SeatError(_("There is nothing to answer here any more."))
        ticket = seat.confirmation.ticket
        try:
            right = int(choice) == ticket.check_correct
        except (TypeError, ValueError):
            raise SeatError(_("Please choose one of the answers.")) from None
        if right:
            seat.check_passed = True
            seat.save(update_fields=["check_passed"])
            audit.record(seat.member.number, "seat.check_passed", seat)
            return True
        seat.check_attempts += 1
        seat.save(update_fields=["check_attempts"])
        audit.record(seat.member.number, "seat.check_failed", seat, attempts=seat.check_attempts)
        if seat.check_attempts >= MAX_WRONG:
            replace_seat(seat, _("the answer to the small question was not right"))
        return False


def cast(seat, vote, reason="", anonymous=False, ranking=None):
    """Vote yes or no after passing the check. Pays the review time. Then the round is evaluated.

    When a delegate is chosen from several applicants, a yes comes with a ranking, best first."""
    if vote not in ("yes", "no"):
        raise SeatError(_("Please answer yes or no."))
    reason = (reason or "").strip()
    if vote == "no" and len(reason) < MIN_REASON:
        raise SeatError(_("Please write why, in a few words (at least %(n)s letters).") % {"n": MIN_REASON})
    with transaction.atomic():
        seat = Seat.objects.select_for_update().get(pk=seat.pk)
        _need_yes_no(seat)
        if not member_services.is_verified(seat.member):  # HF-13
            raise SeatError(_("Only members can answer here."))
        state = seat_state(seat)
        if state == "check":
            raise SeatError(_("Please answer the small question first."))
        if state != "vote":
            raise SeatError(_("It is too late to answer here."))
        ranking = _checked_ranking(seat.confirmation.ticket, vote, ranking)
        seat.vote, seat.reason, seat.voted_at, seat.ranking = vote, reason, timezone.now(), ranking
        seat.answered, seat.anonymous = True, bool(anonymous)
        seat.save(update_fields=["vote", "reason", "voted_at", "answered", "anonymous", "ranking"])
        audit.record(seat.member.number, "seat.voted", seat, vote=vote)
        _pay(seat)
        evaluate(seat.confirmation.root)
        return seat


def _checked_ranking(ticket, vote, ranking):
    """For a choice between several applicants, a yes must rank at least one of them, each at most once."""
    applicants = (ticket.action_payload or {}).get("applicants") if ticket.type == "delegate_choice" else None
    if not applicants or len(applicants) < 2 or vote != "yes":
        return None
    try:
        ranking = [int(i) for i in (ranking or [])]
    except (TypeError, ValueError):
        ranking = []
    if not ranking or len(set(ranking)) != len(ranking) or not set(ranking) <= set(applicants):
        raise SeatError(_("Please choose at least one person, and nobody twice."))
    return ranking


def review_minutes(seat) -> int:
    """How much time is paid for this answer."""
    ticket = seat.confirmation.ticket
    if ticket.type == "one_person_check" or (ticket.type == "hours_check" and seat.confirmation.root.round != "panel"):
        return get_param("governance.one_person_units.check_minutes")
    if seat.confirmation.root.round == "panel":
        return get_param("governance.panel.review_minutes")
    return get_param("governance.confirmers.review_minutes")


def _pay(seat):
    """Every seat that answers is paid as coordination hours (docs/05 section 3 item 8)."""
    from apps.units import services as unit_services

    ticket, minutes = seat.confirmation.ticket, review_minutes(seat)
    if not minutes:
        return
    try:
        entry = unit_services.record_coordination(
            seat.member,
            minutes,
            _("Looked at topic %(number)s") % {"number": ticket.number},
            ref_type="seat",
            ref_id=seat.pk,
        )
    except unit_services.UnitError as e:  # a closed month must not stop a vote
        audit.record("system", "seat.pay_failed", seat, error=str(e))
        return
    seat.paid_entry = entry
    seat.save(update_fields=["paid_entry"])


def declare_conflict(seat):
    """'I have a conflict of interest': the member is replaced and never drawn for this ticket again."""
    with transaction.atomic():
        seat = Seat.objects.select_for_update().get(pk=seat.pk)
        if seat_state(seat) not in ("check", "vote"):
            raise SeatError(_("It is too late to change this."))
        Conflict.objects.get_or_create(ticket=seat.confirmation.ticket, member=seat.member)
        audit.record(seat.member.number, "seat.conflict", seat)
        replace_seat(seat, _("this member should not decide about it"))


def replace_seat(seat, why):
    """Replace a seat with a newly drawn member. If nobody is left, the seat counts as a 'no'."""
    root = seat.confirmation.root
    ticket = seat.confirmation.ticket
    if root.round == "mediation":
        from . import mediation

        return mediation.replace(seat, why)
    chain = 0
    s = seat
    while s.replaces_id:
        chain += 1
        s = s.replaces
    allowed = chain < get_param("governance.confirmers.max_replacements")
    new = None
    if allowed:
        deadline_hours = get_param(
            "governance.panel.deadline_hours" if root.round == "panel" else "governance.confirmers.deadline_hours"
        )
        replacement = drawing.draw(ticket, "replacement", 1, parent=root, replaces=seat, deadline_hours=deadline_hours)
        new = replacement.seats.first()
    seat.replaced = new is not None
    if new is None:
        seat.vote, seat.reason, seat.voted_at = "no", _("No answer: %(why)s") % {"why": why}, timezone.now()
    seat.save(update_fields=["replaced", "vote", "reason", "voted_at"])
    audit.record("system", "seat.replaced" if new else "seat.counted_as_no", seat, why=str(why))
    if new is None:
        evaluate(root)
    return new


# --- Counting ---


def needed(root, n):
    """How many yes votes approve, for n seats."""
    if root.round == "panel":
        return get_param("governance.panel.majority") if n >= get_param("governance.panel.size") else n // 2 + 1
    if root.ticket.type == "trust_review":  # the elected trust review group decides by majority (docs/07 section 5)
        return n // 2 + 1
    rule = get_param("governance.confirmers.rule")
    if rule == "all_but_one":
        return max(n - 1, 1)
    if rule == "majority":
        return n // 2 + 1
    return n  # all_yes


def evaluate(root):
    """Approve, reject or wait. Safe to call twice."""
    with transaction.atomic():
        root = Confirmation.objects.select_for_update().get(pk=root.pk)
        if root.status != "open":
            return root.status
        seats = active_seats(root)
        n = len(seats)
        yes = sum(1 for s in seats if s.vote == "yes")
        no = sum(1 for s in seats if s.vote == "no")
        need = needed(root, n)
        ticket = root.ticket
        if n and yes >= need:
            root.status = "approved"
            root.save(update_fields=["status"])
            if (ticket.action_payload or {}).get("then") == "referendum" and ticket.status != "referendum":
                _start_referendum(ticket)  # the confirmers only checked that the proposal is complete
                return "approved"
            from . import actions

            actions.approve(ticket, how=root.round)
            return "approved"
        if n == 0 or no > n - need:
            root.status = "rejected"
            root.save(update_fields=["status"])
            if root.round == "panel":
                _reject(ticket, _("Members looked at it again, and too few of them said yes."))
            elif _no_is_final(ticket, seats):
                _reject(ticket, _("A member chosen at random said no."))
            elif ticket.type == "trust_review":  # the group's majority is final
                _reject(ticket, _("The members chosen for this said no."))
            else:
                start_panel(ticket)
            return "rejected"
        return "open"


def _no_is_final(ticket, seats) -> bool:
    """A checker's "no" to hours typed in by hand is final: no panel (owner, 2026-12-25). The petition stays open.

    Somebody who never answered has not said no, so silence alone still goes to a panel.
    """
    return ticket.type == "hours_check" and any(s.vote == "no" and s.answered for s in seats)


def _start_referendum(ticket):
    """After a completeness check the vote of all members follows (docs/01 section 4, docs/01 section 3)."""
    from apps.members.models import PrivateFile
    from apps.votes import services as vote_services

    p = ticket.action_payload
    args = dict(p.get("referendum") or {})
    forecast = PrivateFile.objects.filter(pk=p["forecast_id"]).first() if p.get("forecast_id") else None
    question = p.get("question") or ticket.title
    vote_services.schedule_referendum(ticket, question, forecast=forecast, **args)


def _reject(ticket, note):
    """A final 'no' after the panel: the petition time starts (P07 builds the petition itself)."""
    from . import actions

    days = get_param("governance.petition.days")
    ticket.petition_until = timezone.now() + timedelta(days=days)
    ticket.save(update_fields=["petition_until"])
    ticket_services.set_status(ticket, "rejected", note)
    when = on_day(ticket.petition_until)
    text = _(
        "The answer to “%(title)s” is no. Until %(when)s anybody can start a petition, so that all members vote on it."
    ) % {
        "title": ticket.title,
        "when": when,
    }
    people = {s.member for c in ticket.confirmations.all() for s in c.seats.all()}
    if ticket.author_id:
        people.add(ticket.author)
    for m in people:
        notify(m, text, f"/tickets/{ticket.number}/")
    actions.reject(ticket)


def reasons(ticket):
    """Every 'no' reason of both rounds, without names unless the member chose to show them (docs/05 section 3)."""
    rows = []
    for s in Seat.objects.filter(confirmation__ticket=ticket, vote="no", answered=True).select_related("member"):
        rows.append({"reason": s.reason, "name": None if s.anonymous else s.member.display_name})
    return rows


# --- Deadlines (a job, every ten minutes) ---


def process_deadlines(now=None):
    """Replace silent seats, count missing votes as 'no', and send reminders. Safe to run twice."""
    now = now or timezone.now()
    from . import mediation

    open_seats = Seat.objects.filter(vote__isnull=True, replaced=False, confirmation__status="open").exclude(
        pk__in=mediation.seats_that_help().values("pk")
    )
    late = 0
    for seat in open_seats.filter(deadline__lte=now).select_related("confirmation", "member"):
        if seat.confirmation.root.status != "open":
            continue
        replace_seat(seat, _("did not answer in time"))
        late += 1
    for seat in open_seats.filter(
        deadline__gt=now, deadline__lte=now + timedelta(hours=24), reminded_at__isnull=True
    ).select_related("confirmation", "member"):
        notify(
            seat.member,
            _("Please do not forget: you were chosen to look at “%(title)s”. Your answer is needed within 24 hours.")
            % {"title": seat.confirmation.ticket.title},
            f"/seat/{seat.pk}/",
            email=True,
        )
        seat.reminded_at = now
        seat.save(update_fields=["reminded_at"])
    mediation.process_deadlines(now)
    # Tickets that found nobody to draw yet are tried again.
    from .models import Ticket

    for ticket in Ticket.objects.filter(status="open", decision_method="confirmers", confirmations__isnull=True):
        start_confirmers(ticket)
    return late


def how_it_is_decided(ticket) -> str:
    """One or two sentences for the page of a topic: who decides, and how. Empty when nothing is decided there."""
    if ticket.status not in ("open", "confirming", "panel") or ticket.type == "mediation":
        return ""
    root = ticket.confirmations.filter(parent__isnull=True).exclude(round="group").order_by("-id").first()
    if root is None:
        council = ticket.decision_method == "council" and ticket.scope_unit_id
        return _("The colleagues of this workplace decide.") if council else ""
    seats = len(active_seats(root))
    if root.round == "panel":
        return _("%(n)s members chosen at random look at it again. At least %(yes)s of them have to say yes.") % {
            "n": seats,
            "yes": needed(root, seats),
        }
    if ticket.type == "trust_review":
        return _("The members chosen for this decide. More than half of them have to say yes.")
    if seats == 1:
        return _("One member chosen at random looks at it.")
    if needed(root, seats) == seats:
        return _("%(n)s members chosen at random look at it. All of them have to say yes.") % {"n": seats}
    return _("%(n)s members chosen at random look at it. %(yes)s of them have to say yes.") % {
        "n": seats,
        "yes": needed(root, seats),
    }


def seat_rows(ticket):
    """What the ticket page shows about the deciders: 'Confirmer 1-4' until decided, then names (unless anonymous)."""
    rounds = []
    for root in ticket.confirmations.filter(parent__isnull=True):
        decided = root.status != "open"
        title = _("12 members chosen at random") if root.round == "panel" else _("Members chosen at random")
        label = _("Member %(n)s") if root.round == "panel" else _("Member %(n)s")
        rows = []
        seats = Seat.objects.filter(confirmation__in=_family(root), replaced=False).select_related("member")
        for i, s in enumerate(seats.order_by("confirmation_id", "drawn_order"), start=1):
            row = {"label": label % {"n": i}, "name": None, "vote": None, "reason": ""}
            if s.vote is not None:
                row["answered"] = True
            if decided:
                row["name"] = None if s.anonymous else s.member.display_name
                row["vote"] = s.vote
                row["reason"] = s.reason if s.vote == "no" else ""
            rows.append(row)
        rounds.append({"title": title, "status": root.status, "rows": rows, "confirmation": root})
    return rounds
