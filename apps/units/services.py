from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit
from apps.core.rotation import next_in_rotation
from apps.core.tally import count
from apps.core.words import hm, month, on_day, plain
from apps.members import services as member_services
from apps.rules.services import get_param

from .models import JoinRequest, Unit, UnitMembership

COORDINATION_SLUG = "coordination"

# Called with (unit, member) after a worker left a unit; unions use it to hand over a delegate's role at once.
WORKER_LEFT_HOOKS: list = []

# Called with (unit) when a unit gets its second worker. P03.T03 adds the default council rules here.
SECOND_WORKER_HOOKS: list = []


class UnitError(ValueError):
    """A plain-words reason why something cannot be done."""


def coordination_unit():
    """The one system unit that holds Unicorn's own coordination work."""
    return Unit.objects.get(slug=COORDINATION_SLUG)


# --- Workers and the council ---


def workers(unit):
    return UnitMembership.objects.filter(unit=unit, left_at__isnull=True).select_related("member")


def council_members(unit):
    return workers(unit).filter(is_council=True)


def is_worker(member, unit) -> bool:
    return workers(unit).filter(member=member).exists()


def is_council_member(member, unit) -> bool:
    return council_members(unit).filter(member=member).exists()


def called(text):
    """A workplace by its short name in the address, or by its name when only one is called that. None otherwise."""
    text = (text or "").strip()
    found = Unit.objects.filter(slug=text.lower()).first()
    if found or not text:
        return found
    same = Unit.objects.filter(name__iexact=text).exclude(status__in=("closed", "merged"))[:2]
    return same[0] if len(same) == 1 else None


def has_council(unit) -> bool:
    """HF-20: a unit with two or more workers has a working council."""
    return workers(unit).count() >= 2


def admission_rule(unit) -> str:
    """How new workers join. The unit's council rules decide (P03.T03); until then, the default."""
    from . import council_rules

    rules = council_rules.current(unit)
    return rules.admission if rules else get_param("governance.council.admission")


def _add_worker(unit, member):
    """Add an active worker. Caller holds the transaction."""
    membership = UnitMembership.objects.create(unit=unit, member=member, joined_at=timezone.now())
    audit.record(member.number, "unit.worker_joined", unit)
    if workers(unit).count() == 2:
        for hook in SECOND_WORKER_HOOKS:
            hook(unit)
    return membership


def add_first_worker(unit, member):
    """The first worker of a unit is its founder and its first responsible."""
    with transaction.atomic():
        membership = _add_worker(unit, member)
        if responsible(unit) is None:
            _start_responsibility(unit, member, "founder")
        return membership


def request_to_join(unit, member, message="", posting=None):
    """Ask to work in a unit; `posting` is the search for people that this answers, if any (P15.T30)."""
    if not member_services.is_verified(member):  # HF-13
        raise UnitError(_("Only members can work with others. You can do it as soon as you are one."))
    if unit.status in ("closed", "closing", "merged"):
        raise UnitError(_("This workplace takes nobody new at the moment."))
    with transaction.atomic():
        if is_worker(member, unit):
            raise UnitError(_("You work there already."))
        existing = JoinRequest.objects.filter(unit=unit, member=member, status="open").first()
        if existing:
            return existing
        if posting is not None and (posting.unit_id != unit.pk or posting.status != "open"):
            posting = None
        request = JoinRequest.objects.create(unit=unit, member=member, message=message, posting=posting)
        audit.record(member.number, "unit.join_requested", unit)
        if admission_rule(unit) == "open":
            _accept(request, decider=None)
        else:
            _tell_deciders(request)
        return request


def _tell_deciders(request):
    from apps.core.notify import notify

    unit = request.unit
    text = _("%(who)s would like to work with you at %(unit)s. Please answer.") % {
        "who": request.member.display_name,
        "unit": unit.name,
    }
    for w in council_members(unit) if has_council(unit) else workers(unit):
        notify(w.member, text, f"/units/{unit.slug}/", email=True)


def _tell_answer(request):
    """Whoever asked is told the answer (P15.T30)."""
    from apps.core.notify import notify

    words = {"unit": request.unit.name}
    if request.status == "accepted":
        text = _("%(unit)s said yes: you work there from now on. Welcome!") % words
    else:
        text = _("%(unit)s cannot take you now. You can look for another one, or work on your own.") % words
    notify(request.member, text, f"/units/{request.unit.slug}/", email=True)


def _accept(request, decider):
    request.status = "accepted"
    request.decided_by = decider
    request.decided_at = timezone.now()
    request.save(update_fields=["status", "decided_by", "decided_at"])
    _add_worker(request.unit, request.member)
    from . import finding

    finding.answered(request)


def can_decide_joins(member, unit) -> bool:
    """A council member, or the single worker of a one-person unit."""
    count = workers(unit).count()
    if count == 1:
        return is_worker(member, unit)
    return is_council_member(member, unit)


def decide_join(request, decider, accept):
    with transaction.atomic():
        request = JoinRequest.objects.select_for_update().get(pk=request.pk)
        if request.status != "open":
            raise UnitError(_("Somebody has answered this already."))
        if not member_services.is_verified(decider) or not can_decide_joins(decider, request.unit):
            raise UnitError(_("Only the people who decide for this workplace can say who joins."))
        if accept:
            if not member_services.is_verified(request.member):
                raise UnitError(_("Only members can work with others. You can do it as soon as you are one."))
            _accept(request, decider)
        else:
            request.status = "declined"
            request.decided_by = decider
            request.decided_at = timezone.now()
            request.save(update_fields=["status", "decided_by", "decided_at"])
        audit.record(
            decider.number, "unit.join_decided", request.unit, accepted=bool(accept), member=request.member.number
        )
        _tell_answer(request)
        return request


def leave_unit(member, unit):
    with transaction.atomic():
        membership = (
            UnitMembership.objects.select_for_update().filter(unit=unit, member=member, left_at__isnull=True).first()
        )
        if membership is None:
            raise UnitError(_("You do not work there."))
        membership.left_at = timezone.now()
        membership.save()
        audit.record(member.number, "unit.worker_left", unit)
        current = responsible(unit)
        if current is not None and current.member_id == member.pk:
            _hand_over(unit, "handover", exclude={member.pk})
        for hook in WORKER_LEFT_HOOKS:
            hook(unit, member)


def _default_rules_hook(unit):
    from . import council_rules

    council_rules.create_default(unit)


SECOND_WORKER_HOOKS.append(_default_rules_hook)


# --- Council decisions ---

# kind -> function(decision) run when a decision of that kind is approved. P03.T06 adds close_unit.
DECISION_ACTIONS: dict = {}

# Functions called with (decision) when a decision is opened and when it is closed. The tickets app adds one of each,
# so that every council decision also has a ticket (P06.T07) and this app never imports it.
DECISION_OPENED_HOOKS: list = []
DECISION_CLOSED_HOOKS: list = []


def _apply_rules_change(decision):
    from . import council_rules

    council_rules.new_version(decision.unit, decision.payload, decision)


DECISION_ACTIONS["rules_change"] = _apply_rules_change


def open_decision(member, unit, title, text="", kind="other", payload=None):
    """A council member opens a decision. In a one-person unit there is nothing to vote on: it takes effect at once."""
    if not member_services.is_verified(member) or not can_decide_joins(member, unit):
        raise UnitError(_("Only the people who decide for this workplace can ask the others."))
    return _create_decision(unit, member, title, text, kind, payload)


def open_system_decision(unit, title, text="", kind="other", payload=None):
    """A decision opened by the system for a unit's council, for example a suggestion from another part of the app."""
    return _create_decision(unit, None, title, text, kind, payload)


def _create_decision(unit, member, title, text, kind, payload):
    from datetime import timedelta

    from . import council_rules
    from .models import CouncilDecision

    rules = council_rules.current(unit)
    days = rules.vote_days if rules else get_param("governance.council.vote_days")
    now = timezone.now()
    with transaction.atomic():
        decision = CouncilDecision.objects.create(
            unit=unit,
            title=title,
            text=text,
            kind=kind,
            payload=payload or {},
            opened_by=member,
            opens_at=now,
            closes_at=now + timedelta(days=days),
        )
        audit.record(member.number if member else "system", "unit.decision_opened", decision, kind=kind)
        for hook in DECISION_OPENED_HOOKS:
            hook(decision)
        if not has_council(unit):
            _finish(decision, approved=True, result={"one_person_unit": True})
        return decision


def vote(decision, member, choice):
    from .models import CouncilVote

    if choice not in ("yes", "no", "abstain"):
        raise UnitError(_("Please choose one of the answers."))
    with transaction.atomic():
        from .models import CouncilDecision

        decision = CouncilDecision.objects.select_for_update().get(pk=decision.pk)
        if decision.status != "open" or timezone.now() >= decision.closes_at:
            raise UnitError(_("This is decided already."))
        if not member_services.is_verified(member) or not is_council_member(member, decision.unit):
            raise UnitError(_("Only the people who decide for this workplace can answer."))
        if CouncilVote.objects.filter(decision=decision, member=member).exists():
            raise UnitError(_("You have answered this already."))
        CouncilVote.objects.create(decision=decision, member=member, vote=choice)
        audit.record(member.number, "unit.decision_voted", decision)
        council_ids = set(council_members(decision.unit).values_list("member_id", flat=True))
        voted = set(decision.votes.values_list("member_id", flat=True))
        if council_ids <= voted:
            tally(decision)
        return decision


def tally(decision):
    """Count the votes of the current council and close the decision. Safe to call twice."""
    from . import council_rules
    from .models import CouncilDecision

    with transaction.atomic():
        decision = CouncilDecision.objects.select_for_update().get(pk=decision.pk)
        if decision.status != "open":
            return decision
        council_ids = set(council_members(decision.unit).values_list("member_id", flat=True))
        votes = [v.vote for v in decision.votes.all() if v.member_id in council_ids]
        rules = council_rules.current(decision.unit)
        rule = rules.decision_rule if rules else get_param("governance.council.decision_rule")
        quorum = rules.quorum if rules else get_param("governance.council.quorum")
        counted = count(votes, rule, quorum, len(council_ids))
        result = {
            "yes": counted.yes,
            "no": counted.no,
            "abstain": counted.abstain,
            "council_size": len(council_ids),
            "rule": rule,
        }
        if not counted.quorum_met:
            result["reason"] = "quorum"
        approved = counted.approved
        return _finish(decision, approved, result)


def _finish(decision, approved, result):
    decision.status = "approved" if approved else "rejected"
    decision.result = result
    decision.save(update_fields=["status", "result"])
    audit.record("system", "unit.decision_closed", decision, status=decision.status)
    if approved and decision.kind in DECISION_ACTIONS:
        DECISION_ACTIONS[decision.kind](decision)
    for hook in DECISION_CLOSED_HOOKS:
        hook(decision)
    return decision


def close_due_decisions(now=None):
    from .models import CouncilDecision

    count = 0
    for d in CouncilDecision.objects.filter(status="open", closes_at__lte=now or timezone.now()):
        tally(d)
        count += 1
    return count


# --- The responsible and rotation ---


def responsible(unit):
    """The current Responsibility row, or None."""
    from .models import Responsibility

    return Responsibility.objects.filter(unit=unit, ends_at__isnull=True).select_related("member").first()


def my_units_overview(member):
    """The units a member works in, each with its number of offers in the market and of drafts (P15.T19).

    A unit is in the market only through its published offers: the market lists offers, not units.
    """
    from django.db.models import Count, Q

    if member is None:
        return []
    ids = member.unit_memberships.filter(left_at__isnull=True).values("unit_id")
    return list(
        Unit.objects.filter(pk__in=ids)
        .exclude(kind="coordination")
        .annotate(
            in_market=Count("offers", filter=Q(offers__status="active")),
            drafts=Count("offers", filter=Q(offers__status="draft")),
        )
        .order_by("name")
    )


def can_edit_unit(member, unit) -> bool:
    """The unit's profile, offers and recipes: the responsible, or any council member (the default)."""
    current = responsible(unit)
    if current is not None and current.member_id == member.pk:
        return True
    return is_council_member(member, unit) or (workers(unit).count() == 1 and is_worker(member, unit))


def _start_responsibility(unit, member, how, declined_by=None):
    from .models import Responsibility

    row = Responsibility.objects.create(
        unit=unit, member=member, starts_at=timezone.now(), how=how, declined_by=declined_by or []
    )
    audit.record(member.number, "unit.responsible_started", unit, how=how)
    return row


def days_responsible(unit, member, now=None) -> int:
    from .models import Responsibility

    now = now or timezone.now()
    total = 0
    for r in Responsibility.objects.filter(unit=unit, member=member):
        total += ((r.ends_at or now) - r.starts_at).days
    return total


def _next_responsible(unit, exclude):
    """The active council member with the fewest days as responsible; ties go to the earliest joined."""
    candidates = [(m.member, m.joined_at) for m in council_members(unit)]
    return next_in_rotation(candidates, lambda member: days_responsible(unit, member), exclude)


def _notify(member, subject, body):
    from django.core import mail

    if member is None:  # an outside customer has no account here
        return
    audit.record("system", "notice.sent", member, subject=subject)
    if not member.deleted and member.status == "member":
        mail.send_mail(subject, body, None, [member.user.email])


def _hand_over(unit, how, exclude, declined_by=None):
    """End the current responsibility and start the next one. Caller holds the transaction."""
    current = responsible(unit)
    if current is not None:
        current.ends_at = timezone.now()
        current.save(update_fields=["ends_at"])
    skip = set(exclude) | set(declined_by or [])
    chosen = _next_responsible(unit, skip)
    if chosen is None:
        return None
    row = _start_responsibility(unit, chosen, how, declined_by=declined_by)
    _notify(
        chosen,
        _("You speak for %(unit)s now") % {"unit": unit.name},
        _(
            "It is your turn: you are the contact person of %(unit)s now. If you cannot do it, you can pass it "
            "on, on the page of the workplace."
        )
        % {"unit": unit.name},
    )
    if current is not None and current.member_id != chosen.pk:
        _notify(
            current.member,
            _("You are no longer the contact person of %(unit)s") % {"unit": unit.name},
            _("Thank you. Now it is the turn of the next one of you."),
        )
    return row


def rotate_due(now=None):
    """Pass the responsibility on in every council unit whose turn is older than its rotation time."""
    from . import council_rules
    from .models import Responsibility

    now = now or timezone.now()
    count = 0
    for current in Responsibility.objects.filter(ends_at__isnull=True).select_related("unit"):
        unit = current.unit
        if unit.status in ("closed", "merged") or not has_council(unit):
            continue
        rules = council_rules.current(unit)
        months = rules.rotation_months if rules else get_param("governance.council.rotation_months")
        if member_services._add_months(current.starts_at, months) > now:
            continue
        with transaction.atomic():
            current = Responsibility.objects.select_for_update().get(pk=current.pk)
            if current.ends_at is not None:
                continue
            if _hand_over(unit, "rotation", exclude={current.member_id}) is not None:
                count += 1
    return count


def decline_turn(member, unit):
    """The responsible declines; the next worker is chosen at once."""
    with transaction.atomic():
        current = responsible(unit)
        if current is None or current.member_id != member.pk:
            raise UnitError(_("You are not the contact person of this workplace."))
        declined = list(current.declined_by) + [member.pk]
        row = _hand_over(unit, "rotation", exclude={member.pk}, declined_by=declined)
        if row is None:
            # everybody declined: the turn starts again with the one who has held it least
            row = _hand_over(unit, "rotation", exclude=set())
        audit.record(member.number, "unit.turn_declined", unit)
        return row


def _left_unicorn(member):
    """Whoever leaves Unicorn passes on every turn as contact person at once, and leaves every workplace."""
    from .models import Responsibility

    for r in Responsibility.objects.filter(member=member, ends_at__isnull=True).select_related("unit"):
        _hand_over(r.unit, "handover", exclude={member.pk})
    for m in UnitMembership.objects.filter(member=member, left_at__isnull=True):
        m.left_at = timezone.now()
        m.save()


if _left_unicorn not in member_services.LEAVE_STEPS:
    member_services.LEAVE_STEPS.append(_left_unicorn)


# --- Opening, ending trials, going dormant, closing ---

CLOSE_CHECKS: list = []  # check(unit) -> list[str] of plain-words reasons; P05 adds open production orders


def _slug_for(name):
    from django.utils.text import slugify

    base = slugify(name)[:70] or "unit"
    if base in RESERVED_SLUGS:
        base = f"{base}-unit"
    slug, n = base, 2
    while Unit.objects.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


RESERVED_SLUGS = {"open", "requests", "decisions", "me", "hours", "people"}


def works_in(member, ending=False) -> list:
    """The units a member works in now, without the coordination unit and those that are over.

    `ending`: also those that are closing. They take nothing new, but they still finish what was ordered."""
    over = ["closed", "merged"] if ending else ["closing", "closed", "merged"]
    rows = member.unit_memberships.filter(left_at__isnull=True).exclude(unit__kind="coordination")
    rows = rows.exclude(unit__status__in=over).select_related("unit")
    return [m.unit for m in rows.order_by("unit__name")]


def _second_reason(member, data) -> dict:
    """Why a member who already works in a unit opens another one (owner, 2026-12-25). Nobody approves the reason."""
    mine = works_in(member)
    if not mine:
        return {}
    reason, words = (data.get("reason") or "").strip(), (data.get("reason_words") or "").strip()[:300]
    if reason not in dict(Unit.SECOND_REASONS):
        raise UnitError(
            _("You work at %(units)s already. Please say why this work cannot be done there.")
            % {"units": ", ".join(u.name for u in mine)}
        )
    if reason == "other" and not words:
        raise UnitError(_("Please write why, in a few words."))
    return {"second_reason": reason, "second_reason_words": words}


def open_unit(member, data):
    """Open a unit. Hard-frame checks block (HF-13, HF-17); the plan check never refuses (HF-15).

    Whoever already works in a unit gives a `reason` for another one (one of `Unit.SECOND_REASONS`, P15.T30).
    """
    from datetime import timedelta  # noqa: F401

    from apps.plan import check as plan_check

    from . import council_rules  # noqa: F401

    if not member_services.is_verified(member):  # HF-13
        raise UnitError(_("Only members can open a workplace. You can do it as soon as you are one."))
    kind = data.get("kind")
    licence = data.get("licence_kind_required", "")
    if licence and not member_services.has_verified_licence(member, licence):  # HF-17
        raise UnitError(
            _(
                "The law asks for a licence for this work. Please add yours on the page “What I can do”, and "
                "wait until somebody has looked at it."
            )
        )
    second = _second_reason(member, data)
    # HF-17 (owner, 2026-12-20): insurance is asked for, never required; offers show the answer to buyers.
    result = plan_check.check(
        {
            "type": "open_unit",
            "kind": kind,
            "name": data.get("name", ""),
            "member": member.number,
            "trade_code": data.get("trade_code", ""),
        }
    )
    now = timezone.now()
    fields = {
        k: data[k]
        for k in (
            "name",
            "kind",
            "mode",
            "description",
            "trade_code",
            "town",
            "postcode",
            "country",
            "cover_radius_km",
            "licence_kind_required",
            "insurance_confirmed",
        )
        if k in data
    }
    with transaction.atomic():
        unit = Unit(slug=_slug_for(data["name"]), created_by=member, last_activity_at=now, **fields, **second)
        if result.color == "red":
            unit.status = "paused"
            unit.status_note = _("Members chosen at random look at it first.")  # HF-15: a ticket, never a refusal
        else:
            unit.status = "trial"
            unit.opened_at = now
            unit.trial_until = member_services._add_months(now, get_param("governance.units.trial_months"))
        unit.save()
        add_first_worker(unit, member)
        audit.record(
            member.number,
            "unit.opened",
            unit,
            check=result.color,
            points=[{"color": p.color, "text": p.text} for p in result.points],
            **({"second_because": second["second_reason"]} if second else {}),
        )
        from apps.tickets import briefs

        if result.color == "red":
            briefs.open_unit(unit, member, result)  # HF-15: the random confirmers decide before it opens
        elif result.color == "amber":
            briefs.post_check_unit(unit, member, result)  # it opened at once; random confirmers review it later
        return unit


PROFILE_FIELDS = ("name", "description", "mode", "town", "postcode", "country", "insurance_confirmed")


def update_profile(member, unit, data):
    """The responsible or a council member changes the unit's profile (docs/06 section 1). The slug stays. `mode`, when
    a unit makes things, can be changed too (owner, 2026-12-25, P15.T36): what is ordered already is made as planned."""
    if not member_services.is_verified(member) or not can_edit_unit(member, unit):  # HF-13
        raise UnitError(_("Only the people who decide for this workplace can change this."))
    changes = {}
    for key in PROFILE_FIELDS:
        if key not in data:
            continue
        value = data[key]
        if isinstance(value, str):
            value = value.strip()
        if key == "name" and not value:
            raise UnitError(_("Please give your workplace a name."))
        if key == "country":
            value = (value or "").upper()
        if key == "mode" and value not in dict(Unit.MODES):
            raise UnitError(_("Please choose when you make things."))
        if getattr(unit, key) != value:
            changes[key] = (getattr(unit, key), value)
            setattr(unit, key, value)
    if not changes:
        return unit
    with transaction.atomic():
        unit.save(update_fields=list(changes))
        audit.record(member.number, "unit.profile_changed", unit, fields=sorted(changes))
    return unit


def end_trials(now=None):
    now = now or timezone.now()
    count = 0
    for unit in Unit.objects.filter(status="trial", trial_until__lte=now):
        unit.status = "open"
        unit.save(update_fields=["status"])
        audit.record("system", "unit.trial_ended", unit)
        count += 1
    return count


def mark_dormant(now=None):
    """Open units with no activity for `dormant_after_months` become dormant."""
    now = now or timezone.now()
    cutoff = member_services._add_months(now, -get_param("governance.units.dormant_after_months"))
    count = 0
    for unit in Unit.objects.filter(status="open").exclude(kind="coordination"):
        last = unit.last_activity_at or unit.opened_at
        if last is not None and last < cutoff:
            unit.status = "dormant"
            unit.save(update_fields=["status"])
            audit.record("system", "unit.dormant", unit)
            count += 1
    return count


def reopen_unit(member, unit):
    if not is_worker(member, unit):
        raise UnitError(_("Only the people who work there can open it again."))
    if unit.status != "dormant":
        raise UnitError(_("This workplace is open already."))
    unit.status = "open"
    unit.last_activity_at = timezone.now()
    unit.save(update_fields=["status", "last_activity_at"])
    audit.record(member.number, "unit.reopened", unit)
    return unit


def release_unit(unit):
    """A paused unit starts its trial: its opening was approved."""
    with transaction.atomic():
        unit = Unit.objects.select_for_update().get(pk=unit.pk)
        if unit.status != "paused":
            return unit
        now = timezone.now()
        unit.status, unit.status_note, unit.opened_at = "trial", "", now
        unit.trial_until = member_services._add_months(now, get_param("governance.units.trial_months"))
        unit.save(update_fields=["status", "status_note", "opened_at", "trial_until"])
        audit.record("system", "unit.released", unit)
        return unit


# Functions called with (unit) when a unit is paused by a decision; the market releases its open orders (P06.T10).
PAUSE_HOOKS: list = []


def pause_unit(unit, reason):
    """Pause a unit after a panel said it should not keep working. Its open orders are released."""
    with transaction.atomic():
        unit = Unit.objects.select_for_update().get(pk=unit.pk)
        if unit.status in ("closed", "merged", "paused"):
            return unit
        unit.status, unit.status_note = "paused", str(reason)[:120]
        unit.save(update_fields=["status", "status_note"])
        audit.record("system", "unit.paused", unit, reason=str(reason))
        for hook in PAUSE_HOOKS:
            hook(unit)
        return unit


def touch(unit):
    """Record that something happened in the unit (hours, orders, bookings)."""
    Unit.objects.filter(pk=unit.pk).update(last_activity_at=timezone.now())


def close_unit(unit, reason, member=None, decision=None, ticket=None):
    """Close a unit: by an approved council decision or ticket, or by the single worker of a one-person unit.

    Returns the list of reasons that still block closing (the unit stays `closing`), or [] when it is closed.
    """
    if not (reason or "").strip():
        raise UnitError(_("Please write why the workplace closes."))
    with transaction.atomic():
        unit = Unit.objects.select_for_update().get(pk=unit.pk)
        by_decision = decision is not None and decision.unit_id == unit.pk and decision.status == "approved"
        alone = (
            member is not None
            and workers(unit).count() == 1
            and is_worker(member, unit)
            and member_services.is_verified(member)
        )
        by_ticket = ticket is not None and ticket.status == "approved"
        if not (by_decision or alone or by_ticket):
            raise UnitError(
                _("All of you decide together whether the workplace closes. Please ask your colleagues first.")
            )
        if unit.status in ("closed", "merged"):
            return []
        blockers = [r for check in CLOSE_CHECKS for r in check(unit)]
        if blockers:
            unit.status = "closing"
            unit.save(update_fields=["status"])
            audit.record("system", "unit.closing", unit, reason=reason, blockers=blockers)
            return blockers
        unit.status = "closed"
        unit.closed_at = timezone.now()
        unit.save(update_fields=["status", "closed_at"])
        audit.record("system", "unit.closed", unit, reason=reason)
        return []


DECISION_ACTIONS["close_unit"] = lambda decision: close_unit(
    decision.unit, decision.text or decision.title, decision=decision
)


# --- Recording hours ---

BERLIN = ZoneInfo("Europe/Berlin")


def period_for_date(day):
    """The ledger period (calendar month, Europe/Berlin) that contains `day`."""
    from datetime import datetime, time

    from apps.ledger.services import current_period

    return current_period(datetime.combine(day, time(12, 0), tzinfo=BERLIN))


def _week_minutes(member, day, exclude=None):
    from datetime import timedelta

    from django.db.models import Sum

    from .models import HoursEntry

    monday = day - timedelta(days=day.weekday())
    rows = HoursEntry.objects.filter(
        member=member, date__range=(monday, monday + timedelta(days=6)), status__in=COUNTED_STATUSES
    )
    if exclude is not None:
        rows = rows.exclude(pk=exclude)
    return rows.aggregate(t=Sum("minutes"))["t"] or 0


COUNTED_STATUSES = ("submitted", "approved", "pending_sale", "paid")


def create_draft(member, unit, date, minutes, activity="other", note="", ref_type="", ref_id=""):
    from .models import HoursEntry

    if not isinstance(minutes, int) or not 1 <= minutes <= 1440:
        raise UnitError(_("Please write a time between 1 minute and 24 hours."))
    if activity not in dict(HoursEntry.ACTIVITIES):
        raise UnitError(_("Please choose what kind of work it was."))
    return HoursEntry.objects.create(
        member=member,
        unit=unit,
        date=date,
        minutes=minutes,
        activity=activity,
        note=note[:300],
        ref_type=ref_type,
        ref_id=str(ref_id),
    )


def submit_hours(entry):
    """Send a draft for approval. Checks the worker, the date, the period and the weekly limit."""
    from .models import HoursEntry

    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.status != "draft":
            raise UnitError(_("You have sent these hours already."))
        if entry.unit.kind != "coordination" and not is_worker(entry.member, entry.unit):
            raise UnitError(_("You can only enter hours for a workplace where you work."))
        if entry.date > timezone.now().astimezone(BERLIN).date():
            raise UnitError(_("This day is still to come. Please choose the day on which you worked."))
        period = period_for_date(entry.date)
        if period.status != "open":
            raise UnitError(_("This month is over and paid. You cannot add hours to it any more."))
        limit = int(get_param("membership.max_unicorn_hours_per_week") * 60)
        entry.needs_extra_approval = _week_minutes(entry.member, entry.date, exclude=entry.pk) + entry.minutes > limit
        entry.period = period
        entry.status = "submitted"
        entry.submitted_at = timezone.now()
        entry.save()
        touch(entry.unit)
        audit.record(entry.member.number, "hours.submitted", entry, minutes=entry.minutes, unit=entry.unit_id)
        if entry.by_hand and _approved_by_system(entry.unit):
            start_hand_check(entry)  # one person alone: the person served, or random members (owner, 2026-12-20)
            entry.refresh_from_db()
        elif _approved_by_system(entry.unit):
            approve_hours(entry)
            entry.refresh_from_db()
        return entry


def record_hours(member, unit, date, minutes, **kw):
    return submit_hours(create_draft(member, unit, date, minutes, **kw))


def record_coordination(member, minutes, note, ref_type="", ref_id=""):
    """Governance work (reviews, panels, mediation, tasks): hours of the coordination unit, approved by the system.

    Anyone may do it, so the member need not be a worker of that unit (docs/05 section 1 item 4).
    """
    today = timezone.now().astimezone(BERLIN).date()
    return record_hours(
        member,
        coordination_unit(),
        today,
        minutes,
        activity="coordination",
        note=note,
        ref_type=ref_type,
        ref_id=ref_id,
    )


def start_timer(member, unit):
    from .models import TimerSession

    if not is_worker(member, unit):
        raise UnitError(_("You can only enter hours for a workplace where you work."))
    hand_rule(unit)  # the timer types hours in by hand, so the same rule applies (P15.T21)
    with transaction.atomic():
        if TimerSession.objects.filter(member=member).exists():
            raise UnitError(_("The clock is running already."))
        return TimerSession.objects.create(member=member, unit=unit, started_at=timezone.now())


def stop_timer(member, now=None):
    """Stop the timer and make a draft entry with the minutes rounded to the nearest minute (at least one)."""
    from .models import TimerSession

    now = now or timezone.now()
    with transaction.atomic():
        timer = TimerSession.objects.select_for_update().filter(member=member).first()
        if timer is None:
            raise UnitError(_("The clock is not running."))
        minutes = max(1, min(1440, round((now - timer.started_at).total_seconds() / 60)))
        day = timer.started_at.astimezone(BERLIN).date()
        try:
            activity = hand_rule(timer.unit)
        except UnitError:
            activity = "other"  # a timer started before the rule; sending the draft will say why it cannot go
        entry = create_draft(member, timer.unit, day, minutes, activity=activity, note=_("Taken with the clock"))
        entry.by_hand = True
        entry.save(update_fields=["by_hand"])
        timer.delete()
        return entry


# --- Hours typed in by hand (owner, 2026-12-20, P15.T21) ---

HAND_ACTIVITIES = ("social", "project")


def running_plan_minutes(unit):
    """(minutes the running plan gives this unit's investments, the plan's first day), or None if it names none."""
    from django.db.models import Sum

    from apps.plan.services import running_period

    period = running_period()
    variant = period.adopted_variant if period else None
    if variant is None:
        return None
    items = variant.investments.filter(unit=unit)
    if not items.exists():
        return None
    hours = items.aggregate(t=Sum("hours"))["t"] or 0
    return int(hours * 60), period.starts_on


def hand_rule(unit) -> str:
    """The activity of hours typed in by hand in this unit, or a UnitError that says where its hours come from.

    Hours are typed in by hand only where nobody buys the work: in social units (free for their users, paid
    from the tax) and in plan projects. Everywhere else they come from what was ordered (docs/11, 2026-12-20).
    """
    if unit.kind == "coordination":
        raise UnitError(
            _(
                "Hours for deciding together are written down by themselves when you vote, look at something or "
                "finish a task."
            )
        )
    if unit.kind == "social":
        return "social"
    if running_plan_minutes(unit) is not None:
        return "project"
    raise UnitError(
        _(
            "At %(unit)s your hours come from what people order from you. When something is done, you enter "
            "how long it took. Only for free help, and for projects of the plan for the year, can you write "
            "your hours down yourself."
        )
        % {"unit": unit.name}
    )


def hand_units(member):
    """The member's units where hours may be typed in by hand."""
    found = []
    for m in member.unit_memberships.filter(left_at__isnull=True).select_related("unit"):
        try:
            hand_rule(m.unit)
        except UnitError:
            continue
        found.append(m.unit)
    return found


def _check_project_budget(unit, minutes, exclude=None):
    from django.db.models import Sum

    from .models import HoursEntry

    budget, since = running_plan_minutes(unit)
    used = (
        HoursEntry.objects.filter(unit=unit, activity="project", by_hand=True, date__gte=since)
        .filter(status__in=COUNTED_STATUSES)
        .exclude(pk=exclude)
        .aggregate(t=Sum("minutes"))["t"]
        or 0
    )
    if used + minutes > budget:
        raise UnitError(
            _("The plan for the year gives this project %(plan)s, and %(used)s are written down already.")
            % {"plan": hm(budget), "used": hm(used)}
        )


def _served(member, served):
    if served is None:
        return None
    if served.pk == member.pk:
        raise UnitError(
            _("You cannot say yes to your own hours. Leave the field empty if you helped nobody from Unicorn.")
        )
    if not member_services.is_verified(served):
        raise UnitError(
            _("This person is not a member yet, so they cannot say yes to your hours. Please leave the field empty.")
        )
    return served


def record_hours_by_hand(member, unit, date, minutes, note="", served=None):
    """Hours typed in by hand (or with the timer), only in social units and plan projects."""
    activity = hand_rule(unit)
    if not is_worker(member, unit):
        raise UnitError(_("You can only enter hours for a workplace where you work."))
    served = _served(member, served)
    if activity == "project":
        _check_project_budget(unit, minutes if isinstance(minutes, int) else 0)
    entry = create_draft(member, unit, date, minutes, activity=activity, note=note)
    entry.by_hand, entry.served_member = True, served
    entry.save(update_fields=["by_hand", "served_member"])
    return submit_hours(entry)


def submit_hand_draft(entry, served=None):
    """Send a timer's draft: the same rule as for hours typed in by hand."""
    entry.activity = hand_rule(entry.unit)
    entry.served_member = _served(entry.member, served)
    if entry.activity == "project":
        _check_project_budget(entry.unit, entry.minutes, exclude=entry.pk)
    entry.by_hand = True
    entry.save(update_fields=["activity", "served_member", "by_hand"])
    return submit_hours(entry)


def start_hand_check(entry):
    """A person working alone typed hours in: the member served confirms; otherwise random members check."""
    from datetime import timedelta

    from apps.core.jobs import enqueue

    if entry.served_member_id and not entry.needs_extra_approval:
        from django.urls import reverse

        from apps.core.notify import notify

        hours = get_param("economy.services.customer_confirm_hours")
        notify(
            entry.served_member,
            _(
                "%(member)s (%(unit)s) says: I worked %(time)s for you on %(date)s. Is that right? Please "
                "say yes or no within %(hours)s hours. If you do not answer, two members chosen at random "
                "look at it."
            )
            % {
                "member": entry.member.display_name,
                "time": hm(entry.minutes),
                "unit": entry.unit.name,
                "date": on_day(entry.date),
                "hours": hours,
            },
            reverse("units:confirm_served", args=[entry.pk]),
            email=True,
        )
        enqueue(
            "units.hand_hours_due",
            {"entry": entry.pk},
            run_after=timezone.now() + timedelta(hours=hours),
            dedupe_key=f"units.hand_hours_due:{entry.pk}",
        )
        return entry
    return open_hand_check(entry, _("No member was named who got the help.") if not entry.served_member_id else "")


def open_hand_check(entry, why=""):
    """Two random members of the area check the hours (anywhere if too few live there or they are too slow)."""
    from apps.tickets import briefs

    from .models import HoursEntry

    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().select_related("unit", "member").get(pk=entry.pk)
        if entry.status != "submitted" or entry.check_ticket_id:
            return entry
        ticket = briefs.hours_check(entry, why)
        entry.check_ticket = ticket
        entry.save(update_fields=["check_ticket"])
        audit.record("system", "hours.check_opened", entry, ticket=ticket.number)
        return entry


def hand_hours_due(now=None):
    """Hand hours whose person served did not answer in time go to random members. Safe to run twice."""
    from datetime import timedelta

    from .models import HoursEntry

    cutoff = (now or timezone.now()) - timedelta(hours=get_param("economy.services.customer_confirm_hours"))
    count = 0
    waiting = HoursEntry.objects.filter(by_hand=True, status="submitted", served_member__isnull=False)
    for entry in waiting.filter(check_ticket__isnull=True, submitted_at__lte=cutoff):
        if not _approved_by_system(entry.unit):
            continue  # a council approves these
        open_hand_check(entry, _("The person who got the help did not answer in time."))
        count += 1
    return count


def served_answer(entry, member, yes, reason=""):
    """The member served answers. Yes approves and pays; no sends the hours to two random members."""
    from .models import HoursApproval, HoursEntry

    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().select_related("unit", "member").get(pk=entry.pk)
        if entry.served_member_id != member.pk:
            raise UnitError(_("These hours do not wait for you."))
        if entry.status != "submitted" or entry.check_ticket_id:
            raise UnitError(_("These hours do not wait for your answer any more."))
        if not yes:
            audit.record(member.number, "hours.served_said_no", entry)
            why = _("The person who got the help says: %(reason)s") % {"reason": (reason or "").strip()[:200] or "-"}
            return open_hand_check(entry, why)
        HoursApproval.objects.create(
            entry=entry, approver=member, approved_at=timezone.now(), reason=_("The person who got the help said yes.")
        )
        audit.record(member.number, "hours.confirmed_by_served", entry)
        return _finish_approval(entry)


def approve_checked_hours(entry, ticket):
    """The random members said yes: each of them approves, with the ticket as the reason, and the hours are paid.

    A checker's no is final, but a petition can bring the hours before all members: if they vote yes, that is the
    approval (owner, 2026-12-25, P15.T27).
    """
    from apps.tickets.models import Seat

    from .models import HoursApproval, HoursEntry

    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().get(pk=entry.pk)
        now = timezone.now()
        if entry.status == "rejected" and ticket.petitions.filter(status="succeeded").exists():
            HoursApproval.objects.create(
                entry=entry,
                approver=None,
                approved_at=now,
                reason=_("All members voted yes: %(number)s") % {"number": ticket.number},
            )
            entry.rejection_reason = ""
            entry.save(update_fields=["rejection_reason"])
            audit.record("system", "hours.approved_by_vote", entry, ticket=ticket.number)
            return _finish_approval(entry)
        if entry.status != "submitted":
            raise UnitError(_("These hours do not wait for a yes any more."))
        yes = Seat.objects.filter(confirmation__ticket=ticket, vote="yes").select_related("member")
        for seat in yes:
            HoursApproval.objects.create(
                entry=entry,
                approver=seat.member,
                approved_at=now,
                reason=(_("Members chosen at random said yes: %(number)s") % {"number": ticket.number})[:300],
            )
        audit.record("system", "hours.checked", entry, ticket=ticket.number, approvals=len(yes))
        return _finish_approval(entry)


def reject_checked_hours(entry, ticket, reasons):
    from .models import HoursEntry

    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.status != "submitted":
            return entry
        entry.status = "rejected"
        entry.rejection_reason = (
            _("Members chosen at random said no (%(number)s): %(reasons)s")
            % {"number": ticket.number, "reasons": reasons or "-"}
        )[:300]
        entry.save(update_fields=["status", "rejection_reason"])
        audit.record("system", "hours.rejected", entry, ticket=ticket.number)
        _tell_not_confirmed(entry, ticket)
        return entry


def _tell_not_confirmed(entry, ticket):
    """The worker reads why, and what they can still do (P15.T27)."""
    from apps.core.notify import notify

    text = _(
        "Your hours at %(unit)s on %(date)s (%(time)s) were not accepted. If you did work them, you can send "
        "them again and say more about what you did."
    ) % {"time": hm(entry.minutes), "unit": entry.unit.name, "date": on_day(entry.date)}
    if ticket.petition_until:
        text += " " + _("Or you can collect signatures until %(when)s, so that all members vote on it.") % {
            "when": on_day(ticket.petition_until)
        }
    notify(entry.member, text, f"/tickets/{ticket.number}/", email=True)


# --- Approving and paying hours (HF-20) ---


def today():
    return timezone.now().astimezone(BERLIN).date()


def works_alone(unit) -> bool:
    """Whether one person works here, so that no colleague can look at their hours."""
    return workers(unit).count() == 1


def _approved_by_system(unit) -> bool:
    return unit.kind == "coordination" or works_alone(unit)


def _approvals_needed(entry, approvals) -> bool:
    """True when the approvals so far are enough under the council's rules."""
    from . import council_rules

    rules = council_rules.current(entry.unit)
    rule = rules.hours_approval if rules else get_param("governance.council.hours_approval")
    count = len(approvals)
    if entry.needs_extra_approval:
        return count >= 2 and all(a.reason.strip() for a in approvals)
    if rule == "any_other_member":
        return count >= 1
    if rule == "two_members":
        return count >= 2
    boss = responsible(entry.unit)  # responsible_or_other
    if boss is not None and any(a.approver_id == boss.member_id for a in approvals):
        return True
    return count >= 2


def approve_hours(entry, approver=None, reason=""):
    """Record an approval; pay when enough approvals exist. Never lets a member approve their own hours (HF-20)."""
    from .models import HoursApproval, HoursEntry

    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.status != "submitted":
            raise UnitError(_("These hours do not wait for a yes any more."))
        unit = entry.unit
        if approver is None:
            if not _approved_by_system(unit):
                raise UnitError(_("Your colleagues have to look at these hours."))
            if entry.by_hand and unit.kind != "coordination":
                raise UnitError(_("The person who got the help, or members chosen at random, look at these hours."))
            if entry.needs_extra_approval:
                # OWNER-CHECK: a one-person unit has no council to approve hours over the weekly limit.
                return entry
            HoursApproval.objects.create(entry=entry, approver=None, approved_at=timezone.now())
            return _finish_approval(entry)
        if approver.pk == entry.member_id:
            raise UnitError(_("You cannot say yes to your own hours."))
        if not member_services.is_verified(approver) or not is_council_member(approver, unit):
            raise UnitError(_("Only the people who decide for this workplace can say yes to these hours."))
        if _approved_by_system(unit):
            raise UnitError(_("Nobody has to look at these hours."))
        if entry.approvals.filter(approver=approver).exists():
            raise UnitError(_("You have said yes to these hours already."))
        if entry.needs_extra_approval and not reason.strip():
            raise UnitError(_("This is more than one person should work in a week. If you say yes, please write why."))
        HoursApproval.objects.create(
            entry=entry, approver=approver, approved_at=timezone.now(), reason=reason.strip()[:300]
        )
        audit.record(approver.number, "hours.approved", entry)
        if _approvals_needed(entry, list(entry.approvals.all())):
            return _finish_approval(entry)
        return entry


def _finish_approval(entry):
    entry.status = "approved"
    entry.save(update_fields=["status"])
    if entry.activity == "own_initiative":
        entry.status = "pending_sale"  # paid in P05 when the products sell
        entry.save(update_fields=["status"])
        return entry
    return pay_hours(entry)


def pay_hours(entry):
    """Pay approved hours: gross from Fund 2, then the flat tax back to Fund 2 (HF-1, HF-2, HF-9)."""
    from decimal import Decimal

    from apps.core.money import minutes_to_uniq, uniq
    from apps.ledger import services as ledger

    from .models import HoursEntry

    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.transaction_id or entry.status not in ("approved", "pending_sale"):
            raise UnitError(_("These hours cannot be paid at the moment."))
        if not entry.approvals.exists():  # HF-20: no approval, no payment
            raise UnitError(_("Hours are only paid after somebody has looked at them."))
        assert not get_param("economy.shortage_bonus.enabled")  # the bonus is built in phase 16
        gross = uniq(minutes_to_uniq(entry.minutes) * Decimal(str(get_param("economy.uniq_per_hour"))))
        account = ledger.member_account(entry.member)
        if entry.period is None or entry.period.status != "open":
            # the month closed while somebody still had to look at these hours: they are paid in the open month
            entry.period = ledger.current_period()
            entry.save(update_fields=["period"])
        period = entry.period
        tx = ledger.post(
            "hours_pay",
            _("Your work at %(unit)s on %(date)s: %(time)s")
            % {"time": hm(entry.minutes), "unit": entry.unit.name, "date": on_day(entry.date)},
            [ledger.Leg(ledger.fund2(), -gross), ledger.Leg(account, gross)],
            ref=entry,
            period=period,
        )
        tax = uniq(gross * period.tax_rate)
        if tax:
            ledger.post(
                "tax",
                _("Tax, %(rate)s%%") % {"rate": plain(period.tax_rate * 100)},
                [ledger.Leg(account, -tax), ledger.Leg(ledger.fund2(), tax)],
                ref=entry,
                period=period,
            )
        entry.transaction = tx
        entry.status = "paid"
        entry.save(update_fields=["transaction", "status"])
        audit.record("system", "hours.paid", entry, gross=str(gross), tax=str(tax))
        return entry


def reject_hours(entry, approver, reason):
    from .models import HoursEntry

    if not (reason or "").strip():
        raise UnitError(_("Please write what is not right."))
    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.status != "submitted":
            raise UnitError(_("These hours do not wait for a yes any more."))
        if approver.pk == entry.member_id or not is_council_member(approver, entry.unit):
            raise UnitError(_("Only your colleagues can say no to these hours."))
        entry.status = "rejected"
        entry.rejection_reason = reason.strip()[:300]
        entry.save(update_fields=["status", "rejection_reason"])
        audit.record(approver.number, "hours.rejected", entry)
        _notify(
            entry.member,
            _("Please look at your hours at %(unit)s again") % {"unit": entry.unit.name},
            _("One of your colleagues says that something is not right: %(reason)s")
            % {"reason": entry.rejection_reason},
        )
        return entry


def correct_hours(entry, minutes, reason):
    """Pay again after a mistake: reverse the payment and the tax with written reasons, then pay the right amount.

    Used by an approved `hours_correct` ticket. Ledger rows are never changed; the correction is new rows (HF-7).
    """
    from apps.ledger import services as ledger
    from apps.ledger.models import Transaction

    from .models import HoursEntry

    if not (reason or "").strip():
        raise UnitError(_("Please write why you correct it."))
    if not isinstance(minutes, int) or not 0 <= minutes <= 1440:
        raise UnitError(_("Please write a time between 0 minutes and 24 hours."))
    with transaction.atomic():
        entry = HoursEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.status != "paid" or entry.transaction_id is None:
            raise UnitError(_("Only hours that are paid can be corrected."))
        taxes = list(Transaction.objects.filter(kind="tax", ref_type="hoursentry", ref_id=str(entry.pk)))
        for tx in [*taxes, entry.transaction]:  # the tax first: the member holds only what is left after it
            legs = [ledger.Leg(e.account, -e.amount) for e in tx.entries.select_related("account")]
            ledger.post("correction", reason, legs, ref=tx)
        entry.transaction = None
        if minutes == 0:
            entry.status, entry.rejection_reason = "rejected", str(reason)[:300]
            entry.save(update_fields=["transaction", "status", "rejection_reason"])
        else:
            entry.minutes, entry.status, entry.period = minutes, "approved", ledger.current_period()
            entry.save(update_fields=["transaction", "minutes", "status", "period"])
            pay_hours(entry)
        audit.record("system", "hours.corrected", entry, minutes=minutes, reason=reason)
        return entry


def waiting_for(member, unit):
    """Submitted hours of the unit that this council member may approve."""
    from .models import HoursEntry

    if not is_council_member(member, unit):
        return HoursEntry.objects.none()
    return (
        HoursEntry.objects.filter(unit=unit, status="submitted")
        .exclude(member=member)
        .exclude(approvals__approver=member)
        .select_related("member")
    )


# --- Reports ---


def month_bounds(year, month):
    from datetime import date, timedelta

    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


def unit_report(unit, year, month):
    """Hours of the unit in a month by worker, by activity and by status (drafts left out)."""
    from collections import defaultdict

    from .models import HoursEntry

    first, last = month_bounds(year, month)
    rows = HoursEntry.objects.filter(unit=unit, date__range=(first, last)).exclude(status="draft")
    rows = rows.select_related("member")
    by_worker, by_activity, by_status = defaultdict(int), defaultdict(int), defaultdict(int)
    for e in rows:
        by_worker[e.member.display_name] += e.minutes
        by_activity[e.get_activity_display()] += e.minutes
        by_status[e.get_status_display()] += e.minutes
    return {
        "by_worker": sorted(by_worker.items()),
        "by_activity": sorted(by_activity.items()),
        "by_status": sorted(by_status.items()),
        "total": sum(by_worker.values()),
    }


def my_hours_totals(member):
    """Per month and per unit: paid minutes, gross UNIQ, tax and net."""
    from collections import defaultdict
    from decimal import Decimal

    from apps.core.money import minutes_to_uniq, uniq

    from .models import HoursEntry

    by_month, by_unit = (
        defaultdict(lambda: [0, Decimal(0), Decimal(0)]),
        defaultdict(lambda: [0, Decimal(0), Decimal(0)]),
    )
    for e in HoursEntry.objects.filter(member=member, status="paid").select_related("unit", "period"):
        gross = minutes_to_uniq(e.minutes)
        tax = uniq(gross * e.period.tax_rate)
        for bucket in (by_month[f"{e.period.year}-{e.period.month:02d}"], by_unit[e.unit.name]):
            bucket[0] += e.minutes
            bucket[1] += gross
            bucket[2] += tax
    fmt = lambda d: [(k, v[0], v[1], v[2], v[1] - v[2]) for k, v in sorted(d.items(), reverse=True)]  # noqa: E731
    return fmt(by_month), fmt(by_unit)


def public_numbers(unit, months=12):
    """Approved hours per month and the number of workers: no names."""
    from django.db.models import Sum
    from django.db.models.functions import TruncMonth

    from .models import HoursEntry

    rows = (
        HoursEntry.objects.filter(unit=unit, status__in=["approved", "paid", "pending_sale"])
        .annotate(m=TruncMonth("date"))
        .values("m")
        .annotate(total=Sum("minutes"))
        .order_by("-m")[:months]
    )
    return [(month(r["m"]), r["total"]) for r in rows], workers(unit).count()
