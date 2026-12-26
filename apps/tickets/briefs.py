"""Briefs and check questions for tickets the app makes itself (P06.T07). Member numbers only, never personal data."""

import random

from django.utils.translation import gettext as _

from apps.core.words import long_hm, money, on_day
from apps.core.words import month as month_words

from .services import create_ticket


def _check(question, right, others, hint):
    """A check question with three answers: the right one hidden among two others, in a fixed order."""
    choices = [right] + [o for o in others if o != right][:2]
    while len(choices) < 3:
        choices.append(_("None of these"))
    random.Random(f"{question}{right}").shuffle(choices)
    return {"question": question, "choices": choices, "correct": choices.index(right), "hint": hint}


def with_powers(text, title, powers):
    """The brief and the check question for "Find somebody who does something for all of us": what the member wrote,
    and what this person may do. The deciders have to see both."""
    limit = powers.get("spend_limit_eur") or 0
    lines = [
        text.strip(),
        "",
        _("This person may spend up to %(sum)s of the shared euros.") % {"sum": money(limit)}
        if limit
        else _("This person may not spend shared euros."),
        _("They may sign contracts for all of us.") if powers.get("may_sign") else "",
        _("They may speak for all of us.") if powers.get("may_represent") else "",
    ]
    others = [_("A rule has to be changed"), _("Somebody has to look at hours")]
    check = _check(_("What has to be done?"), title.strip(), others, _("the first line on this page"))
    return "\n".join(line for i, line in enumerate(lines) if line or i == 1), check


def with_tasks(text, tasks):
    """The brief and the check question for a list of tasks: what the member wrote, and the tasks themselves."""
    rows = []
    for t in tasks:
        more = f": {t['description']}" if t.get("description") else ""
        rows.append(f"- {t['title']} ({long_hm(t['minutes'])}){more}")
    n = len(tasks)
    check = _check(_("How many tasks are on the list?"), str(n), [str(n + 1), str(n + 2)], _("the list of the tasks"))
    return "\n".join([text.strip(), "", _("The tasks:"), *rows]), check


def _points(result):
    return [{"color": p.color, "text": p.text} for p in result.points]


def open_unit(unit, member, result):
    from apps.units.models import Unit

    kinds = {k: str(label) for k, label in Unit.KINDS if k != "coordination"}
    lines = [
        _("%(member)s wants to open a workplace: %(name)s.") % {"member": member.number, "name": unit.name},
        _("What it does: %(kind)s.") % {"kind": kinds.get(unit.kind, unit.kind)},
        unit.description or "",
        _("Compared with the plan for the year:"),
        *[f"- {p.text}" for p in result.points],
        _("Shall it open?"),
    ]
    check = _check(
        _("What does the workplace %(name)s do?") % {"name": unit.name},
        kinds.get(unit.kind, unit.kind),
        [v for k, v in kinds.items() if k != unit.kind],
        _("what it does"),
    )
    return create_ticket(
        "open_unit",
        member,
        _("Open a workplace: %(name)s") % {"name": unit.name},
        brief="\n".join(x for x in lines if x),
        check=check,
        action_payload={"unit_id": unit.pk, "units": [unit.pk]},
        plan_check={"color": result.color, "points": _points(result)},
    )


def post_check_unit(unit, member, result):
    check = _check(
        _("What is the name of the workplace?"),
        unit.name,
        [_("Another workplace"), _("No workplace")],
        _("the first sentence"),
    )
    lines = [
        _("The workplace %(name)s has opened. This was noticed when it was compared with the plan for the year:")
        % {"name": unit.name},
        *[f"- {p.text}" for p in result.points if p.color != "green"],
        _("Shall it go on?"),
    ]
    return create_ticket(
        "post_check_unit",
        None,
        _("Look at the new workplace %(name)s") % {"name": unit.name},
        brief="\n".join(lines),
        check=check,
        action_payload={"unit_id": unit.pk, "units": [unit.pk]},
        plan_check={"color": result.color, "points": _points(result)},
    )


def offer_red_check(offer, member, result):
    check = _check(
        _("What is offered?"),
        offer.item.name,
        [_("Something else"), _("Nothing")],
        _("the first sentence"),
    )
    lines = [
        _("%(member)s wants to offer this in the market: %(item)s. The workplace is %(unit)s.")
        % {"member": member.number, "item": offer.item.name, "unit": offer.unit.name},
        _("Compared with the plan for the year:"),
        *[f"- {p.text}" for p in result.points],
        _("Shall it be in the market?"),
    ]
    return create_ticket(
        "offer_red_check",
        member,
        _("A new offer for the market: %(item)s") % {"item": offer.item.name},
        brief="\n".join(lines),
        check=check,
        action_payload={"offer_id": offer.pk, "units": [offer.unit_id]},
        plan_check={"color": result.color, "points": _points(result)},
    )


def verify_licence(licence):
    kinds = {k: str(label) for k, label in licence.KINDS}
    check = _check(
        _("Which licence is it about?"),
        kinds.get(licence.kind, licence.kind),
        [v for k, v in kinds.items() if k != licence.kind],
        _("the first sentence"),
    )
    brief = _(
        "%(number)s says that they have this licence: %(kind)s. Please open the paper on this page. Is it "
        "this licence, is it still valid, and does it belong to this member? Please do not tell anybody what "
        "you see."
    ) % {"number": licence.member.number, "kind": kinds.get(licence.kind, licence.kind)}
    return create_ticket(
        "verify_licence",
        licence.member,
        _("Look at a licence: %(kind)s") % {"kind": kinds.get(licence.kind, licence.kind)},
        brief=brief,
        check=check,
        action_payload={"licence_id": licence.pk, "document_id": licence.document_id},
    )


def _open_ticket_exists(type, key, value) -> bool:
    from .models import Ticket

    return any(
        (t.action_payload or {}).get(key) == value
        for t in Ticket.objects.filter(type=type).exclude(status__in=["done", "rejected", "withdrawn", "expired"])
    )


def duplicate_suspected(newer, older, kind):
    if _open_ticket_exists("duplicate_suspected", "members", [newer.number, older.number]):
        return None
    kinds = {
        "email": _("email address"),
        "phone": _("phone number"),
        "iban": _("bank account"),
        "name_birth": _("name and day of birth"),
    }
    check = _check(
        _("What is the same in both accounts?"),
        str(kinds.get(kind, kind)),
        [str(v) for k, v in kinds.items() if k != kind],
        _("the first sentence"),
    )
    brief = _(
        "The accounts %(a)s and %(b)s have the same %(kind)s. Do both belong to the same person? Yes means: "
        "it is one person with two accounts, and the newer account is locked. No means: they are two "
        "different people."
    ) % {"a": older.number, "b": newer.number, "kind": kinds.get(kind, kind)}
    return create_ticket(
        "duplicate_suspected",
        None,
        _("Is %(a)s the same person as %(b)s?") % {"a": older.number, "b": newer.number},
        brief=brief,
        check=check,
        action_payload={"newer": newer.number, "older": older.number, "members": [newer.number, older.number]},
    )


def hours_review(offer, kind, month, value, extra=""):
    what = (
        _("The hours that were paid do not fit what this workplace made.")
        if kind == "hours"
        else _("This workplace got more materials than it needs for what it made.")
    )
    check = _check(
        _("What is it about?"),
        _("The hours") if kind == "hours" else _("The materials"),
        [_("The hours"), _("The materials"), _("The prices")],
        _("the first sentence"),
    )
    brief = "\n".join(
        [
            _("The workplace %(unit)s makes this: %(item)s. It is about %(month)s.")
            % {"unit": offer.unit.name, "item": offer.item.name, "month": month_words(month)},
            what,
            _("The difference is %(value)s.") % {"value": value},
            extra,
            _("Can these numbers be right? Yes means: they stay as they are. No means: 12 members look at them again."),
        ]
    )
    return create_ticket(
        "hours_review",
        None,
        _("Look at the numbers of %(unit)s for %(month)s") % {"unit": offer.unit.name, "month": month_words(month)},
        brief=brief,
        check=check,
        action_payload={"offer_id": offer.pk, "kind": kind, "month": f"{month:%Y-%m}", "units": [offer.unit_id]},
    )


def one_person_check(unit, member, month, minutes):
    check = _check(
        _("Which workplace is it about?"),
        unit.name,
        [_("Another workplace"), _("No workplace")],
        _("the first sentence"),
    )
    brief = _(
        "One person works at %(unit)s: %(member)s. For %(month)s they wrote down %(hours)s. Please look at "
        "the page of the workplace and at what it offers. Can these hours be right?"
    ) % {"unit": unit.name, "member": member.number, "month": month_words(month), "hours": long_hm(minutes)}
    return create_ticket(
        "one_person_check",
        None,
        _("Look at the hours of %(unit)s") % {"unit": unit.name},
        brief=brief,
        check=check,
        action_payload={"unit_id": unit.pk, "month": f"{month:%Y-%m}", "units": [unit.pk], "members": [member.number]},
    )


def hours_check(entry, why=""):
    """Two random members of the area check hours typed in by hand by a person working alone (owner, 2026-12-20)."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.rules.services import get_param

    unit, member = entry.unit, entry.member
    time = long_hm(entry.minutes)
    check = _check(
        _("How much time is it about?"),
        time,
        [long_hm(entry.minutes + 60), long_hm(entry.minutes + 120)],
        _("the first sentence"),
    )
    lines = [
        _("%(member)s works alone at %(unit)s (%(kind)s) and wrote down %(time)s for %(date)s.")
        % {
            "member": member.number,
            "kind": unit.get_kind_display(),
            "unit": unit.name,
            "time": time,
            "date": on_day(entry.date),
        },
        _("What they did: %(activity)s. In their words: %(note)s")
        % {"activity": entry.get_activity_display(), "note": entry.note or "-"},
        why,
        _("It is more than usual for one week.") if entry.needs_extra_approval else "",
        _(
            "Nobody buys this work: all of us pay for it together, through the tax. Please look at the page "
            "of the workplace and its earlier hours. Can this be right? If both of you say yes, the hours "
            "are paid. If one of you says no, they are not paid, and that is final. If you say no, please "
            "write why."
        ),
    ]
    payload = {
        "entry_id": entry.pk,
        "units": [unit.pk],
        "members": [n for n in (member.number, getattr(entry.served_member, "number", None)) if n],
    }
    prefix = "".join(ch for ch in (unit.postcode or "") if ch.isdigit())[:2]
    if len(prefix) == 2:  # the area of the work, until the first answers are due; then anyone
        until = timezone.now() + timedelta(hours=get_param("governance.confirmers.deadline_hours"))
        payload["draw_area"] = {"country": (unit.country or "DE").upper(), "prefix": prefix, "until": until.isoformat()}
    return create_ticket(
        "hours_check",
        None,
        _("Look at hours that were written down: %(time)s at %(unit)s") % {"time": time, "unit": unit.name},
        brief="\n".join(line for line in lines if line),
        check=check,
        action_payload=payload,
    )


def audit_failure(run):
    from .models import Ticket

    if Ticket.objects.filter(type="audit_failure").exclude(status__in=["done", "rejected", "approved"]).exists():
        return None  # one open ticket is enough; the nightly check would otherwise open one every night
    n = len(run.findings)
    check = _check(_("How many problems were found?"), str(n), [str(n + 1), str(n + 2)], _("the first sentence"))
    brief = "\n".join(
        [
            _("The books are checked every night. This time something was wrong, %(n)s in all:") % {"n": n},
            *[f"- {f}" for f in run.findings[:20]],
            _("Please find out what happened. Yes means: it is clear. No means: 12 members look at it."),
        ]
    )
    return create_ticket(
        "audit_failure",
        None,
        _("Something is wrong in the books"),
        brief=brief,
        check=check,
        action_payload={"audit_run": run.pk},
    )


def dispute(author, reason_label, what, unit, ref):
    # The words of the market, all three: another word for the same thing would be a wrong answer that is right.
    reasons = [_("I did not get it"), _("It is broken or spoiled"), _("It did not take place as it should")]
    check = _check(_("What is the problem?"), str(reason_label), [str(r) for r in reasons], _("the first sentence"))
    brief = _(
        "A member has a problem with %(what)s from %(unit)s: %(reason)s. The UNIQ stay set aside until the "
        "two have settled it. Yes means: the member is right. No means: the workplace is right."
    ) % {
        "what": what,
        "unit": unit.name,
        "reason": str(reason_label).lower(),
    }
    return create_ticket(
        "flag",
        author,
        _("A problem with an order from %(unit)s") % {"unit": unit.name},
        brief=brief,
        check=check,
        action_payload={"dispute": {"reason": str(reason_label), **ref}, "units": [unit.pk]},
    )


def mediation(author, other, about, happened, wish):
    """The brief and check question of a disagreement, from what the asking member wrote (P15.T28).

    Returns (brief, check); a panel reads it only when the mediators find no agreement."""
    first = (
        _("%(author)s asks for help with a disagreement with %(other)s about %(about)s.")
        if about
        else _("%(author)s asks for help with a disagreement with %(other)s.")
    ) % {"author": author, "other": other, "about": about}
    lines = [first, "", _("What happened, in the words of %(author)s:") % {"author": author}, happened]
    if wish:
        lines += ["", _("A good solution for %(author)s:") % {"author": author}, wish]
    check = _check(
        _("Who asked for help?"), author, [other, _("Nobody: it started by itself")], _("the first sentence")
    )
    return "\n".join(lines), check
