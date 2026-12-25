"""The monthly question to those who bring something for free (P15.T31), and work that is not published yet (T33)."""

from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.waiting import WORK, Waiting

from . import offering
from .models import OwnFreeConfirmation


def still_free(member):
    rows = OwnFreeConfirmation.objects.filter(
        input__provided_by=member, input__offer__status="active", confirmed_at__isnull=True
    ).select_related("input__item", "input__offer__item")
    seen = set()
    for row in rows.order_by("-month"):
        if row.input_id in seen:
            continue
        seen.add(row.input_id)
        words = {"what": row.input.item.name, "offer": row.input.offer.item.name}
        yield Waiting(
            _("Do you still bring %(what)s for free?") % words,
            reverse("catalogue:recipe", args=[row.input.offer_id]),
            _("For %(offer)s. Say yes once a month.") % words,
            WORK,
            "check",
            do=_("Answer"),
        )


def my_offer(member):
    """The answers of "Offer my work" that wait for the next question, or only for the last button."""
    draft = offering.draft_of(member)
    if draft is None or not draft.answers.get("name"):
        return
    words, ready = {"what": draft.answers["name"]}, offering.next_step(draft) == offering.LOOK
    yield Waiting(
        (_("Your offer “%(what)s” is ready") if ready else _("Go on with your offer “%(what)s”")) % words,
        reverse("catalogue:offer_work"),
        _("Look at it once more, then press “Publish”.") if ready else _("A few questions are still open."),
        WORK,
        "pen",
        do=_("Look at it") if ready else _("Go on"),
    )


def register():
    waiting.register(still_free)
    waiting.register(my_offer)
