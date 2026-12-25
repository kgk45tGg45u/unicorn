"""A place in the group that writes the plan, still to be answered (P15.T31)."""

from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.templatetags.ui_tags import day
from apps.core.waiting import DECIDE, Waiting, start_of

from .models import GroupSeat


def seat(member):
    for s in GroupSeat.objects.filter(member=member, accepted__isnull=True, replaced=False).select_related("group"):
        until = s.group.accept_until
        yield Waiting(
            _("You were chosen to help write the plan"),
            reverse("plan:group", args=[s.group_id]),
            _("Say until %(day)s whether you take part.") % {"day": day(until)}
            if until
            else _("Say whether you take part."),
            DECIDE,
            "calendar",
            start_of(until) if until else None,
            do=_("Answer"),
        )


def register():
    waiting.register(seat)
