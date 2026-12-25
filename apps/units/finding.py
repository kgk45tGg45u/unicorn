"""Units that look for people, and units that fit somebody who wants to offer work (owner, 2026-12-25, P15.T30).

Everything here informs (HF-10): whoever is interested asks to join, and the unit decides as before (HF-20). Near
units come first; nothing is ranked by a score.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit
from apps.members import services as member_services
from apps.rules.services import get_param

from . import services
from .models import PeopleWanted
from .services import UnitError

TAKING_PEOPLE = ("trial", "open")
MOST_PEOPLE = 50
MOST_HOURS = 60

# Words that say nothing about the work itself, so that "garden help" does not look like "computer help".
SMALL_WORDS = {
    "and", "for", "from", "help", "home", "house", "make", "making", "our", "people", "service", "small", "some",
    "the", "their", "unit", "with", "work", "working", "workshop", "you", "your",
}  # fmt: skip


def stems(text) -> set:
    """The words of a text, cut to their beginnings: "Gardening" and "garden help" share "garde"."""
    plain = unicodedata.normalize("NFKD", (text or "").casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    words = re.findall(r"\w+", plain)
    return {(w.rstrip("s") or w)[:5] for w in words if len(w) > 2 and w not in SMALL_WORDS}


# --- Near or far ---


def kilometres(member, unit):
    """The distance between a member's postcode and a unit, or None when one of them cannot be placed."""
    from apps.logistics import geo

    if member is None or not member.postcode:
        return None
    km = geo.distance_km(unit, member.country, member.postcode)
    return None if km is None else round(km)


def is_near(member, unit) -> bool:
    """Close enough to work together. Without coordinates: the same country and the same first two digits."""
    from apps.logistics import geo

    if member is None:
        return False
    if unit.country and member.country and unit.country.upper() != member.country.upper():
        return False
    km = kilometres(member, unit)
    if km is not None:
        return km <= get_param("governance.units.join_forces_km")
    a, b = geo.clean(member.postcode), geo.clean(unit.postcode)
    return len(a) >= 2 and a[:2] == b[:2]


# --- "We are looking for people" ---


def post(member, unit, what, people=1, hours_per_week=None, text="", item=None) -> PeopleWanted:
    """The unit's responsible or council says what work it needs people for."""
    if not member_services.is_verified(member) or not services.can_edit_unit(member, unit):  # HF-13
        raise UnitError(_("Only the people who work here can look for others."))
    if unit.status not in TAKING_PEOPLE:
        raise UnitError(_("This workplace is not open now, so it cannot look for people."))
    what = (what or "").strip()[:120] or (item.name if item is not None else "")
    if not what:
        raise UnitError(_("Please say for which work you need people."))
    people = _whole(people, 1, MOST_PEOPLE, _("Please say how many people you need, from 1 to %(most)s."))
    if hours_per_week in (None, ""):
        hours_per_week = None
    else:
        hours_per_week = _whole(hours_per_week, 1, MOST_HOURS, _("Please give the hours a week, from 1 to %(most)s."))
    if PeopleWanted.objects.filter(unit=unit, status="open", what__iexact=what).exists():
        raise UnitError(_("You are already looking for people for this work."))
    posting = PeopleWanted.objects.create(
        unit=unit,
        item=item,
        what=what,
        people=people,
        hours_per_week=hours_per_week,
        text=(text or "").strip()[:500],
        opened_by=member,
    )
    audit.record(member.number, "unit.people_wanted", posting, unit=unit.pk, people=people)
    services.touch(unit)
    return posting


def _whole(value, least, most, problem) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = least - 1
    if not least <= value <= most:
        raise UnitError(problem % {"most": most})
    return value


def stop(member, posting) -> PeopleWanted:
    if not services.can_edit_unit(member, posting.unit):
        raise UnitError(_("Only the people who work here can look for others."))
    if posting.status == "open":
        posting.status, posting.closed_at = "stopped", timezone.now()
        posting.save(update_fields=["status", "closed_at"])
        audit.record(member.number, "unit.people_wanted_stopped", posting)
    return posting


def answered(request):
    """Somebody joined: the search they answered (or the unit's only one) counts them, and ends when it is full."""
    posting = request.posting
    if posting is None:
        running = PeopleWanted.objects.filter(unit=request.unit, status="open")[:2]
        posting = running[0] if len(running) == 1 else None
    if posting is None or posting.status != "open":
        return
    posting = PeopleWanted.objects.select_for_update().get(pk=posting.pk)
    posting.found += 1
    if posting.found >= posting.people:
        posting.status, posting.closed_at = "found", timezone.now()
    posting.save(update_fields=["found", "status", "closed_at"])
    audit.record("system", "unit.people_found", posting, found=posting.found, people=posting.people)


def _open_postings():
    return PeopleWanted.objects.filter(status="open", unit__status__in=TAKING_PEOPLE).select_related("unit", "item")


def _work_of(posting) -> set:
    return stems(posting.what) | stems(posting.item.name if posting.item else "")


def _my_unit_ids(member) -> set:
    if member is None:
        return set()
    return set(member.unit_memberships.filter(left_at__isnull=True).values_list("unit_id", flat=True))


def postings_for(member=None) -> list:
    """Every open search: those that fit the member's skills first, then the near ones, then the newest."""
    skills = set()
    if member is not None:
        for skill in member.skills.all():
            skills |= stems(skill.trade_name)
    mine = _my_unit_ids(member)
    found = []
    for p in _open_postings():
        p.mine = p.unit_id in mine
        p.km = kilometres(member, p.unit)
        p.near = is_near(member, p.unit)
        p.fits = bool(skills & _work_of(p))
        found.append(p)
    return sorted(found, key=lambda p: (not p.fits, not p.near, -p.pk))


# --- Units that fit somebody who wants to offer something ---


@dataclass
class Suggestion:
    unit: object
    posting: object = None  # the search that fits, or None: the unit already makes it nearby
    km: int | None = None
    near: bool = False
    items: list = field(default_factory=list)  # what the unit already makes of this kind


def suggest(member, name, kind="service", item=None, limit=5) -> list:
    """Units a member could work in instead of opening their own.

    First the units that look for people for the same work; for something physical only when they are near. Then,
    for something physical, near units that already make it. The member's own units are left out.
    """
    from apps.catalogue.models import Offer

    wanted = stems(name) | (stems(item.name) if item is not None else set())
    if not wanted and item is None:
        return []
    mine = _my_unit_ids(member)
    found: dict = {}

    def add(unit):
        if unit.pk not in found:
            found[unit.pk] = Suggestion(unit, km=kilometres(member, unit), near=is_near(member, unit))
        return found[unit.pk]

    for p in _open_postings().exclude(unit__in=mine):
        same_item = item is not None and p.item_id == item.pk
        if (same_item or wanted & _work_of(p)) and (kind != "product" or is_near(member, p.unit)):
            s = add(p.unit)
            s.posting = s.posting or p
    if kind == "product":
        same_name = Q(item=item) if item is not None else Q()
        for stem in wanted:
            same_name |= Q(item__name__icontains=stem)
        offers = Offer.objects.filter(same_name, status="active", item__kind="product", unit__status__in=TAKING_PEOPLE)
        for o in offers.exclude(unit__in=mine).select_related("item", "unit"):
            if (item is not None and o.item_id == item.pk) or wanted & stems(o.item.name):
                if is_near(member, o.unit):
                    add(o.unit).items.append(o.item.name)
    order = sorted(
        found.values(),
        key=lambda s: (s.posting is None, not s.near, s.km if s.km is not None else 10**6, s.unit.name.lower()),
    )
    return order[:limit]
