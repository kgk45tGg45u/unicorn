"""Mediation: three mediators from the volunteers, then a panel of 12 if they find no agreement (docs/05 section 9)."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit
from apps.core.notify import notify
from apps.core.words import on_day
from apps.members.models import Member
from apps.rules.services import get_param

from . import actions, draw
from . import services as ticket_services
from .models import MediationMessage, Seat, Ticket

MAX_POSITION_WORDS = 300
MAX_MEDIATOR_MINUTES = 360  # six hours per mediation are paid by the system


class MediationError(ValueError):
    """A plain-words reason why something cannot be done."""


def party_numbers(ticket) -> list[str]:
    return list(ticket.action_payload.get("members", []))


def is_party(member, ticket) -> bool:
    from apps.units import services as unit_services
    from apps.units.models import Unit

    p = ticket.action_payload
    if member.number in p.get("members", []):
        return True
    return any(unit_services.is_worker(member, u) for u in Unit.objects.filter(pk__in=p.get("units", [])))


def seats_that_help():
    """The seats of everybody who helps now: drawn at the start, or drawn for somebody who stepped back."""
    drawn = Q(confirmation__round="mediation") | Q(confirmation__parent__round="mediation")
    return Seat.objects.filter(drawn, replaced=False)


def mediators(ticket):
    return Member.objects.filter(pk__in=seats_that_help().filter(confirmation__ticket=ticket).values("member_id"))


def is_mediator_of(member, ticket) -> bool:
    return mediators(ticket).filter(pk=member.pk).exists()


def running_for(member):
    """The mediations this member helps with that are still running."""
    seats = seats_that_help().filter(member=member)
    return Ticket.objects.filter(
        type="mediation", status="confirming", pk__in=seats.values("confirmation__ticket_id")
    ).order_by("pk")


def open_mediation(author, title, body, parties_members=(), parties_units=(), brief="", check=None, offer=None):
    """A member asks for mediation. `parties_*` name the other side (the asking member is a party too).

    `offer` is the offer the disagreement is about, if any: its messages are what the mediators may read (P15.T28).
    """
    members = {author.number, *(m.number for m in parties_members)}
    units = [u.pk for u in parties_units]
    if len(members) + len(units) < 2:
        raise MediationError(_("Please write who the other side is."))
    payload = {"members": sorted(members), "units": units, "positions": {}, "confirmed": []}
    if offer is not None:
        payload["offer"] = offer.pk
    return ticket_services.create_ticket(
        "mediation", author, title, body, brief=brief, check=check, action_payload=payload
    )


def ask_for_help(author, happened, wish="", other_member=None, other_unit=None, offer=None):
    """ "Ask for help with a disagreement": the member tells what happened; the app writes the brief (P15.T28)."""
    from .briefs import mediation as brief_of

    happened, wish = (happened or "").strip(), (wish or "").strip()
    if not happened:
        raise MediationError(_("Please say in a few words what happened."))
    if other_member is not None and other_member.pk == author.pk:
        raise MediationError(_("Please write who the other side is, not yourself."))
    other = other_unit.name if other_unit is not None else getattr(other_member, "display_name", "")
    about = offer.item.name if offer is not None else ""
    title = (
        _("Disagreement about %(item)s with %(other)s") % {"item": about, "other": other}
        if about
        else _("Disagreement with %(other)s") % {"other": other}
    )
    brief, check = brief_of(author.display_name, other, about, happened, wish)
    return open_mediation(
        author,
        title,
        happened,
        parties_members=[other_member] if other_member is not None else [],
        parties_units=[other_unit] if other_unit is not None else [],
        brief=brief,
        check=check,
        offer=offer,
    )


# Functions called with (ticket) that may name a preferred pool of mediators: (label, set of member ids) or None.
# The unions add one: for two units of the same union, mediators come first from the union's other units.
PREFERRED_POOLS: list = []


def _pool(ticket, eligible, k):
    """Whom to draw `k` mediators from: a preferred pool, else the volunteers, else everyone (None). And its name."""
    volunteers = set(Member.objects.filter(is_mediator=True).values_list("pk", flat=True))
    for chooser in PREFERRED_POOLS:
        found = chooser(ticket)
        if found is None:
            continue
        name, pks = found
        if len([m for m in eligible if m.pk in pks and m.pk in volunteers]) >= k:
            return pks & volunteers, name
    if len([m for m in eligible if m.pk in volunteers]) >= k:
        return volunteers, "volunteers"
    return None, "everyone"


def start(ticket):
    """Draw the mediators, never from the two sides."""
    k = get_param("governance.mediation.mediators")
    eligible = draw.eligible(ticket, "mediation")
    if not eligible:
        ticket_services.set_status(ticket, "open", _("We are looking for members who can help you."))
        return None
    only, label = _pool(ticket, eligible, k)
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        ticket.action_payload = {**ticket.action_payload, "mediator_pool": label}
        ticket.save(update_fields=["action_payload"])
    days = get_param("governance.mediation.days")
    confirmation = draw.draw(ticket, "mediation", k, only=only, deadline_hours=days * 24, needs_check=False)
    ticket_services.set_status(
        ticket, "confirming", _("Three members help both sides to agree, until %(date)s.") % {"date": _date(days)}
    )
    return confirmation


def replace(seat, why):
    """A mediator steps back: somebody else is drawn for the time that is left. When nobody helps any more, a panel
    decides (P15.T38)."""
    ticket = seat.confirmation.ticket
    only, _label = _pool(ticket, draw.eligible(ticket, "mediation"), 1)
    hours_left = (seat.deadline - timezone.now()).total_seconds() / 3600
    drawn = draw.draw(
        ticket,
        "replacement",
        1,
        parent=seat.confirmation.root,
        only=only,
        replaces=seat,
        deadline_hours=hours_left,
        needs_check=False,
    )
    seat.replaced = True
    seat.save(update_fields=["replaced"])
    audit.record("system", "seat.replaced", seat, why=str(why))
    if not mediators(ticket).exists():
        to_panel(ticket)
    return drawn.seats.first()


def _date(days):
    return on_day(timezone.now() + timedelta(days=days))


def _may_see(member, ticket) -> bool:
    return member is not None and (is_party(member, ticket) or is_mediator_of(member, ticket))


def post(ticket, member, body):
    if not _may_see(member, ticket):
        raise MediationError(_("Only the two sides and the members who help them can write here."))
    if ticket.status != "confirming":
        raise MediationError(_("This is over. Nobody can write here any more."))
    if not (body or "").strip():
        raise MediationError(_("Please write something."))
    msg = MediationMessage.objects.create(ticket=ticket, author=member, body=body.strip())
    for other in {*Member.objects.filter(number__in=party_numbers(ticket)), *mediators(ticket)} - {member}:
        notify(
            other,
            _("There is a new message: %(title)s") % {"title": ticket.title},
            f"/tickets/{ticket.number}/mediation/",
        )
    return msg


def messages_for(ticket, member):
    return list(ticket.mediation_messages.select_related("author")) if _may_see(member, ticket) else []


def write_position(ticket, member, text):
    """Each party writes one position of at most 300 words; the panel reads them if there is no agreement."""
    if not is_party(member, ticket):
        raise MediationError(_("Only the two sides can write this."))
    if len((text or "").split()) > MAX_POSITION_WORDS:
        raise MediationError(_("Please write at most %(n)s words.") % {"n": MAX_POSITION_WORDS})
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        positions = dict(ticket.action_payload.get("positions", {}))
        positions[member.number] = (text or "").strip()
        ticket.action_payload = {**ticket.action_payload, "positions": positions}
        ticket.save(update_fields=["action_payload"])
        return ticket


def propose_agreement(ticket, mediator, text):
    """A mediator writes the agreement. Both sides must confirm it."""
    if not is_mediator_of(mediator, ticket):
        raise MediationError(_("Only the members who help can write down a solution."))
    if ticket.status != "confirming" or not (text or "").strip():
        raise MediationError(_("Please write down the solution."))
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        ticket.action_payload = {**ticket.action_payload, "agreement": text.strip(), "confirmed": []}
        ticket.save(update_fields=["action_payload"])
        for m in Member.objects.filter(number__in=party_numbers(ticket)):
            notify(
                m,
                _("Here is a solution for you both. Please read it, and say whether you agree: %(title)s")
                % {"title": ticket.title},
                f"/tickets/{ticket.number}/mediation/",
            )
        return ticket


def _sides(ticket):
    """Each side as a list of the members who can speak for it: single members and the workers of unit parties."""
    from apps.units import services as unit_services
    from apps.units.models import Unit

    sides = [[m] for m in Member.objects.filter(number__in=party_numbers(ticket))]
    for u in Unit.objects.filter(pk__in=ticket.action_payload.get("units", [])):
        sides.append([w.member for w in unit_services.workers(u)])
    return sides


def confirm_agreement(ticket, member):
    """A party confirms the agreement. When every side has, the ticket is done."""
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        p = ticket.action_payload
        if ticket.status != "confirming" or not p.get("agreement"):
            raise MediationError(_("There is no solution yet to which you could agree."))
        if not is_party(member, ticket):
            raise MediationError(_("Only the two sides can agree."))
        confirmed = set(p.get("confirmed", [])) | {member.number}
        ticket.action_payload = {**p, "confirmed": sorted(confirmed)}
        ticket.save(update_fields=["action_payload"])
        if all(any(m.number in confirmed for m in side) for side in _sides(ticket)):
            actions.approve(ticket, how="agreement")
        return ticket


def no_agreement(ticket, member):
    """A mediator says there is no agreement: a panel of 12 decides between the positions."""
    if not is_mediator_of(member, ticket) and not is_party(member, ticket):
        raise MediationError(_("Only the two sides and the members who help them can say this."))
    return to_panel(ticket)


def to_panel(ticket):
    from . import confirm

    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        if ticket.status != "confirming" or ticket.confirmations.filter(round="panel").exists():
            return ticket
        positions = ticket.action_payload.get("positions", {})
        lines = [ticket.brief_md, ""]
        for i, (number, text) in enumerate(positions.items(), start=1):
            lines += [_("What one side says (%(number)s):") % {"n": i, "number": number}, text, ""]
        lines.append(_("Who is right? Yes means: the side that asked for help. No means: the other side."))
        ticket.brief_md = "\n".join(lines).strip()
        ticket.save(update_fields=["brief_md"])
        audit.record("system", "mediation.to_panel", ticket)
        confirm.start_panel(ticket)
        return ticket


def process_deadlines(now=None):
    """Mediations past their time without an agreement go to a panel. Safe to run twice."""
    now = now or timezone.now()
    late = seats_that_help().filter(deadline__lte=now)
    count = 0
    for ticket in Ticket.objects.filter(pk__in=late.values("confirmation__ticket_id")):
        if ticket.status == "confirming":
            to_panel(ticket)
            count += 1
    return count


def record_time(ticket, mediator, minutes):
    """Mediators record their real time; the system approves up to six hours per mediation."""
    from apps.units import services as unit_services

    if not is_mediator_of(mediator, ticket):
        raise MediationError(_("Only the members who help write down their time here."))
    if not isinstance(minutes, int) or minutes < 1:
        raise MediationError(_("Please write how long you worked."))
    from apps.units.models import HoursEntry

    already = sum(
        e.minutes for e in HoursEntry.objects.filter(member=mediator, ref_type="mediation", ref_id=str(ticket.pk))
    )
    if already + minutes > MAX_MEDIATOR_MINUTES:
        raise MediationError(
            _("At most %(h)s hours are paid for one disagreement.") % {"h": MAX_MEDIATOR_MINUTES // 60}
        )
    return unit_services.record_coordination(
        mediator,
        minutes,
        _("Helped with a disagreement (%(number)s)") % {"number": ticket.number},
        ref_type="mediation",
        ref_id=ticket.pk,
    )


def _decided(ticket):
    p = ticket.action_payload
    if p.get("agreement") and ticket.status == "approved" and p.get("confirmed"):
        return {"outcome": "agreement", "text": p["agreement"]}
    side = _("the side that asked for help") if ticket.status == "approved" else _("the other side")
    return {"outcome": "panel", "text": str(_("12 members decided: %(side)s is right.") % {"side": side})}


actions.register("mediation_decided", _decided)
