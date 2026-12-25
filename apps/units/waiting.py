"""What waits for a member at the places where they work: hours, people who want to join, decisions (P15.T31)."""

from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.core import waiting
from apps.core.templatetags.ui_tags import day, daytime, hm
from apps.core.waiting import BUY, DECIDE, WORK, Waiting

from . import services
from .models import CouncilDecision, HoursEntry, JoinRequest, TimerSession


def hours(member):
    timer = TimerSession.objects.filter(member=member).select_related("unit").first()
    if timer is not None:
        yield Waiting(
            _("The clock is running for %(unit)s") % {"unit": timer.unit.name},
            reverse("units:my_hours"),
            _("Since %(when)s. Stop it when you are finished.") % {"when": daytime(timer.started_at)},
            WORK,
            "clock",
            do=_("Look at it"),
        )
    for e in HoursEntry.objects.filter(member=member, status="draft").select_related("unit")[:10]:
        yield Waiting(
            _("%(long)s for %(unit)s are not sent yet") % {"long": hm(e.minutes), "unit": e.unit.name},
            reverse("units:my_hours") + f"#draft-{e.pk}",
            _("From %(day)s. Look at them and send them.") % {"day": day(e.date)},
            WORK,
            "clock",
            do=_("Look at them"),
        )
    served = HoursEntry.objects.filter(served_member=member, status="submitted", check_ticket__isnull=True)
    for e in served.select_related("unit", "member"):
        words = {"who": e.member.display_name, "long": hm(e.minutes), "day": day(e.date)}
        yield Waiting(
            _("Did %(who)s work %(long)s for you?") % words,
            reverse("units:confirm_served", args=[e.pk]),
            _("On %(day)s. Say yes or no.") % words,
            BUY,
            "check",
            do=_("Answer"),
        )


def council(member):
    for unit in services.works_in(member, ending=True):
        n = services.waiting_for(member, unit).count()
        if n:
            title = ngettext(
                "%(n)s entry of hours to look at: %(unit)s", "%(n)s entries of hours to look at: %(unit)s", n
            )
            yield Waiting(
                title % {"n": n, "unit": unit.name},
                reverse("units:approve", args=[unit.slug]),
                _("Your colleagues wrote down their hours. Are they right?"),
                WORK,
                "check",
                do=_("Look at them"),
            )
        if services.can_decide_joins(member, unit):
            for r in JoinRequest.objects.filter(unit=unit, status="open").select_related("member"):
                yield Waiting(
                    _("%(who)s would like to work with you") % {"who": r.member.display_name},
                    reverse("units:unit", args=[unit.slug]) + "#requests",
                    _("At %(unit)s. Read the message, then say yes or no.") % {"unit": unit.name},
                    WORK,
                    "people",
                    do=_("Answer"),
                )
        if services.is_council_member(member, unit):
            decisions = CouncilDecision.objects.filter(unit=unit, status="open").exclude(votes__member=member)
            for d in decisions:
                yield Waiting(
                    _("Your colleagues ask: %(title)s") % {"title": d.title},
                    reverse("units:decision", args=[d.pk]),
                    _("Vote until %(day)s.") % {"day": day(d.closes_at)},
                    DECIDE,
                    "decide",
                    d.closes_at,
                    do=_("Vote"),
                )


def register():
    waiting.register(hours)
    waiting.register(council)
