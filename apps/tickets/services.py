"""Tickets: making them, numbering them, and the steps that decide them (docs/05)."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit
from apps.rules.services import get_param

from . import types
from .models import Ticket, TicketCounter

MAX_BRIEF_WORDS = 500


class TicketError(ValueError):
    """A plain-words reason why something cannot be done."""


def seat_count(ticket) -> int:
    info = types.TYPES[ticket.type]
    return info.confirmers or get_param("governance.confirmers.size")


def _next_number() -> str:
    counter, _created = TicketCounter.objects.select_for_update().get_or_create(pk=1)
    counter.last += 1
    counter.save(update_fields=["last"])
    return f"T-{counter.last:06d}"


def _check_brief(info, brief, check):
    problems = []
    if len((brief or "").split()) > MAX_BRIEF_WORDS:
        problems.append(_("Please write at most %(n)s words.") % {"n": MAX_BRIEF_WORDS})
    if info.needs_brief:
        if not (brief or "").strip():
            problems.append(_("Please write what it is about and why, for the people who decide."))
        check = check or {}
        choices = check.get("choices") or []
        if not (check.get("question") or "").strip() or len(choices) != 3 or not all(str(c).strip() for c in choices):
            problems.append(_("Please write one question with three answers."))
        elif check.get("correct") not in (0, 1, 2):
            problems.append(_("Please say which answer is right."))
    if problems:
        raise TicketError(" ".join(problems))


def create_ticket(
    type,
    author,
    title,
    body="",
    *,
    scope="all",
    scope_unit=None,
    scope_union=None,
    scope_area="",
    scope_country="DE",
    brief="",
    check=None,
    action_payload=None,
    plan_check=None,
    action=None,
    open_now=True,
):
    """Make a ticket. `check` is {"question", "choices": [3 texts], "correct": 0-2, "hint"}."""
    info = types.TYPES.get(type)
    if info is None:
        raise TicketError(_("We do not know this kind of topic."))
    if not (title or "").strip():
        raise TicketError(_("Please write in a few words what it is about."))
    if scope not in types.SCOPES:
        raise TicketError(_("Please choose whom it is about."))
    if scope == "unit" and scope_unit is None:
        raise TicketError(_("Please choose the workplace."))
    if scope == "union" and scope_union is None:
        raise TicketError(_("Please choose the union of workplaces."))
    _check_brief(info, brief, check)
    from . import actions

    action = action or info.action
    found = actions.problems(action, action_payload)
    if found:
        raise TicketError(" ".join(found))
    check = check or {}
    with transaction.atomic():
        ticket = Ticket.objects.create(
            number=_next_number(),
            type=type,
            title=title.strip()[:160],
            body_md=body or "",
            author=author,
            scope=scope,
            scope_unit=scope_unit,
            scope_union=scope_union,
            scope_area=scope_area,
            scope_country=(scope_country or "DE").upper(),
            brief_md=brief or "",
            check_question=check.get("question", ""),
            check_choices=list(check.get("choices") or []),
            check_correct=check.get("correct") or 0,
            check_hint=check.get("hint", ""),
            decision_method=info.method,
            action=action or "",
            action_payload=action_payload or {},
            plan_check=plan_check,
            status="open" if open_now else "draft",
        )
        audit.record(author.number if author else "system", "ticket.created", ticket, type=type)
        if open_now:
            open_ticket(ticket)
        return ticket


def open_ticket(ticket):
    """Send an open ticket to its deciders (the secretariat, P06.T03)."""
    from . import routing

    ticket.status = "open"
    ticket.save(update_fields=["status"])
    return routing.route(ticket)


def is_final(ticket) -> bool:
    return ticket.status in types.FINAL


def set_status(ticket, status, note=""):
    ticket.status = status
    ticket.status_note = note[:300]
    if status in ("approved", "rejected", "done", "expired", "withdrawn") and ticket.decided_at is None:
        ticket.decided_at = timezone.now()
    ticket.save(update_fields=["status", "status_note", "decided_at"])
    audit.record("system", "ticket.status", ticket, status=status)
    return ticket


# --- Comments, helpful marks, notifications ---

EDIT_MINUTES = 15


def _can_take_part(member) -> bool:
    return member is not None and member.status == "member"


def add_comment(ticket, member, body, parent=None):
    from .models import Comment

    if not _can_take_part(member):
        raise TicketError(_("Only members can write here. You can do it as soon as you are one."))
    if not (body or "").strip():
        raise TicketError(_("Please write something."))
    if parent is not None and parent.ticket_id != ticket.pk:
        raise TicketError(_("This answer belongs to another topic."))
    from apps.core.notify import notify

    with transaction.atomic():
        comment = Comment.objects.create(ticket=ticket, author=member, parent=parent, body_md=body.strip())
        audit.record(member.number, "ticket.comment", comment, ticket=ticket.number)
        url = f"/tickets/{ticket.number}/"
        text = _("Somebody wrote something about: %(title)s") % {"title": ticket.title}
        if parent is not None and parent.author_id != member.pk:
            notify(parent.author, text, url)
        if ticket.author_id and ticket.author_id not in (member.pk, getattr(parent, "author_id", None)):
            notify(ticket.author, text, url)
        return comment


def edit_comment(comment, member, body, now=None):
    now = now or timezone.now()
    if comment.author_id != member.pk:
        raise TicketError(_("You can only change what you wrote yourself."))
    if now - comment.created_at > timedelta(minutes=EDIT_MINUTES):
        raise TicketError(_("You can only change it in the first %(n)s minutes.") % {"n": EDIT_MINUTES})
    if not (body or "").strip():
        raise TicketError(_("Please write something."))
    with transaction.atomic():
        audit.record(member.number, "ticket.comment_edited", comment, before=comment.body_md)
        comment.body_md = body.strip()
        comment.edited_at = now
        comment.save(update_fields=["body_md", "edited_at"])
        return comment


def mark_helpful(comment, member):
    from django.db import IntegrityError

    from .models import HelpfulMark

    if not _can_take_part(member):
        raise TicketError(_("Only members can say that something helps."))
    if comment.author_id == member.pk:
        raise TicketError(_("This is your own. Others can say whether it helps."))
    try:
        with transaction.atomic():
            return HelpfulMark.objects.create(comment=comment, member=member)
    except IntegrityError:
        raise TicketError(_("You have said this already.")) from None


def status_words(status) -> str:
    return str(dict(Ticket.STATUSES).get(status, status))


def my_open_seats(member):
    """Seats this member still has to answer."""
    from .models import Seat

    return list(
        Seat.objects.filter(
            member=member,
            vote__isnull=True,
            replaced=False,
            confirmation__ticket__status__in=("confirming", "panel"),
            deadline__gt=timezone.now(),
        ).select_related("confirmation__ticket")
    )


# --- Changing a default through its tier (P07.T05) ---


def _checked_change(key, value, reason):
    """The rule, its new value as it is stored, and the reason. A problem is told before a topic opens."""
    from django.core.exceptions import ValidationError

    from apps.rules.models import Parameter
    from apps.rules.services import validate_value

    p = Parameter.objects.filter(key=key).first()
    if p is None:
        raise TicketError(_("We do not know this rule."))
    try:
        new = validate_value(
            key=p.key, type=p.type, value=value, min_value=p.min_value, max_value=p.max_value, choices=p.choices
        )
    except ValidationError as e:
        raise TicketError(" ".join(e.messages)) from e
    if not (reason or "").strip():
        raise TicketError(_("Please write why the rule should change."))
    return p, new, reason.strip()


def _change_words(rule, new, reason):
    """The title and the text of a topic that changes a rule."""
    from apps.rules import words

    text = _("%(name)s: %(old)s now, %(new)s if this is decided.\n\nWhy: %(reason)s") % {
        "name": words.name(rule),
        "old": words.show(rule, rule.value),
        "new": words.show(rule, new),
        "reason": reason,
    }
    return words.change(rule, rule.value, new), text


def create_parameter_change(author, key, value, reason, brief="", check=None):
    """Propose a new value for a default. The value is checked against its bounds before the ticket opens."""
    from apps.rules import words

    from .briefs import _check

    rule, new, reason = _checked_change(key, value, reason)
    title, text = _change_words(rule, new, reason)
    if not check:
        others = ("logistics.default_cover_radius_km", "membership.vouches_needed", "plan.group_size")
        others = [words.name(k) for k in others if k != key]
        check = _check(_("Which rule would change?"), words.name(rule), others, _("the first line on this page"))
    payload = {"key": key, "new_value": new, "reason": reason, "units": []}
    return create_ticket("parameter_change", author, title, brief=brief or text, check=check, action_payload=payload)


def suggest_change(author, key, value, reason, into=""):
    """From the page of a rule straight to those who decide about it (HF-16). What the yearly plan decides becomes a
    suggestion for the plan or a request for a vote of all members, so nothing has to be refused first."""
    rule, new, reason = _checked_change(key, value, reason)
    if new == rule.value:
        raise TicketError(_("It is like this already. Please choose something else."))
    if rule.tier != "plan":
        return create_parameter_change(author, key, value, reason)
    payload = {"key": key, "new_value": new, "reason": reason, "units": []}
    return _decided_elsewhere(author, into, *_change_words(rule, new, reason), payload)


def turn_parameter_ticket(ticket, member, kind):
    """A plan-tier change that was sent away can become a request for a vote of all, or a plan proposal."""
    if ticket.type != "parameter_change" or ticket.status != "rejected":
        raise TicketError(_("This is not possible with this topic."))
    return _decided_elsewhere(member, kind, ticket.title, ticket.brief_md, ticket.action_payload)


def _decided_elsewhere(member, into, title, text, payload):
    if into == "referendum_request":
        return create_ticket(into, member, title, brief=text, action="change_parameter", action_payload=payload)
    if into == "plan_proposal":  # filed with the plan, so that the group that writes the plans finds it
        from apps.plan import services as plan

        try:
            change = {"key": payload["key"], "value": payload["new_value"]}
            return plan.file_proposal(member, "parameter_change", title, text, change).ticket
        except plan.PlanError as e:
            raise TicketError(str(e)) from e
    if into == "plan_emergency":
        from apps.plan import apply
        from apps.plan import services as plan

        try:
            return apply.propose_emergency(member, {payload["key"]: payload["new_value"]}, payload["reason"])
        except plan.PlanError as e:
            raise TicketError(str(e)) from e
    raise TicketError(_("Please choose what should become of it."))


# --- Changing the hard frame (P07.T06) ---


def create_hard_frame_change(author, rule, new_text, why, code_change, authors, forecast, check=None, brief=""):
    """The expert proposal. Four confirmers check that it is complete, then all members vote (docs/01 section 4)."""
    problems = []
    if not (rule or "").strip():
        problems.append(_("Please write which rule should change."))
    for label, text in (
        (_("the new text"), new_text),
        (_("why it is needed"), why),
        (_("what changes in the program"), code_change),
    ):
        if not (text or "").strip():
            problems.append(_("Please write %(what)s.") % {"what": label})
    if not authors or not all((a.get("name") or "").strip() and (a.get("expertise") or "").strip() for a in authors):
        problems.append(_("Please write who worked on it, and one sentence about what each of them knows."))
    if forecast is None:
        problems.append(_("Please add the forecast as a file."))
    if problems:
        raise TicketError(" ".join(str(p) for p in problems))
    if check is None:
        from .briefs import _check

        check = _check(
            _("Which rule should change?"), rule.strip()[:120], ["HF-6", "HF-9", "HF-13"], _("the first line")
        )
    lines = [
        _("The rule: %(rule)s") % {"rule": rule},
        _("The new text: %(text)s") % {"text": new_text},
        _("Why it is needed: %(why)s") % {"why": why},
        _("What changes in the program: %(code)s") % {"code": code_change},
        _("Who worked on it:"),
        *[f"- {a['name']}: {a['expertise']}" for a in authors],
        brief or "",
    ]
    return create_ticket(
        "hard_frame_change",
        author,
        _("Change a basic rule: %(rule)s") % {"rule": rule},
        brief="\n".join(str(x) for x in lines if x),
        check=check,
        action_payload={
            "rule": rule,
            "new_text": new_text,
            "why": why,
            "code_change": code_change,
            "authors": authors,
            "forecast_id": forecast.pk,
            "then": "referendum",
            "question": str(_("Shall we change this basic rule as suggested?")),
            "referendum": {  # the hard parameters, never the ordinary referendum defaults
                "days": get_param("governance.hard_frame_change.days"),
                "quorum": str(get_param("governance.hard_frame_change.quorum")),
                "majority": get_param("governance.hard_frame_change.majority"),
            },
            "units": [],
        },
    )


def record_release(ticket, operator, tag, commit):
    """An operator records the release that carries an approved hard-frame change. The app never changes its code."""
    if not (operator.user.is_staff and (tag or "").strip() and (commit or "").strip()):
        raise TicketError(_("Only the people who run this site can write this down, with the tag and the commit."))
    if ticket.type != "hard_frame_change" or ticket.status != "in_action":
        raise TicketError(_("This topic does not wait for a new version."))
    with transaction.atomic():
        ticket.action_result = {**ticket.action_result, "release": {"tag": tag.strip(), "commit": commit.strip()}}
        ticket.save(update_fields=["action_result"])
        audit.record(operator.number, "ticket.release_recorded", ticket, tag=tag.strip(), commit=commit.strip())
        return set_status(ticket, "done", _("It is in the program since version %(tag)s.") % {"tag": tag.strip()})
