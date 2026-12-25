"""Tasks a member took or has to confirm, and what they were chosen to carry out (P15.T31)."""

from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.waiting import DECIDE, WORK, Waiting

from .models import Mandate, Task


def tasks(member):
    for t in Task.objects.filter(claimed_by=member, status="claimed").select_related("ticket"):
        yield Waiting(
            _("You took this task: %(title)s") % {"title": t.title},
            reverse("tasks:ticket", args=[t.ticket.number]),
            _("When you are finished, say so here. Then your hours count."),
            WORK,
            "check",
            do=_("Look at it"),
        )
    done = Task.objects.filter(ticket__author=member, status="done", check_ticket__isnull=True)
    for t in done.exclude(claimed_by=member).select_related("ticket"):
        yield Waiting(
            _("Is this task done well: %(title)s?") % {"title": t.title},
            reverse("tasks:ticket", args=[t.ticket.number]),
            _("Look at the result and confirm it."),
            DECIDE,
            "check",
            do=_("Look at it"),
        )


def mandates(member):
    for m in Mandate.objects.filter(delegate=member, status="active").select_related("ticket"):
        yield Waiting(
            _("You were chosen to do this: %(title)s") % {"title": m.ticket.title},
            reverse("tasks:mandate", args=[m.pk]),
            _("When it is done, tell the members how it went."),
            WORK,
            "pen",
            do=_("Look at it"),
        )


def register():
    waiting.register(tasks)
    waiting.register(mandates)
