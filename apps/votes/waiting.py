"""The votes of all members in which this member has not voted yet (P15.T31)."""

from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.templatetags.ui_tags import day
from apps.core.waiting import DECIDE, Waiting

from .models import Referendum


def open_votes(member):
    if member.status != "member":
        return
    now = timezone.now()
    rows = Referendum.objects.filter(status="open", opens_at__lte=now, closes_at__gt=now)
    for r in rows.exclude(voters__member=member).select_related("ticket"):
        yield Waiting(
            _("Vote of all members: %(title)s") % {"title": r.question or r.ticket.title},
            reverse("votes:referendum", args=[r.pk]),
            _("You have one vote, like everyone. Until %(day)s.") % {"day": day(r.closes_at)},
            DECIDE,
            "decide",
            r.closes_at,
            do=_("Vote"),
        )


def register():
    waiting.register(open_votes)
