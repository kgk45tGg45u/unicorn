"""What waits for a member to answer: a seat they were drawn for, and disagreements (P15.T31)."""

from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.templatetags.ui_tags import day
from apps.core.waiting import DECIDE, Waiting

from . import confirm, mediation
from .services import my_open_seats


def seats(member):
    for seat in my_open_seats(member):
        if seat.confirmation.round == "mediation" or confirm.seat_state(seat) not in ("check", "vote"):
            continue
        yield Waiting(
            _("You were chosen to look at this: %(title)s") % {"title": seat.confirmation.ticket.title},
            reverse("tickets:seat", args=[seat.pk]),
            _("Read it and answer until %(day)s.") % {"day": day(seat.deadline)},
            DECIDE,
            "check",
            seat.deadline,
            do=_("Look at it"),
        )


def disagreements(member):
    for ticket in mediation.running_for(member):
        yield Waiting(
            _("Two members ask you to help with a disagreement"),
            reverse("tickets:mediation", args=[ticket.number]),
            _("Help both sides to agree. Your hours count."),
            DECIDE,
            "people",
            do=_("Help"),
        )


def register():
    waiting.register(seats)
    waiting.register(disagreements)
