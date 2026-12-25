"""The monthly question to those who bring something for free (P15.T31)."""

from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.waiting import WORK, Waiting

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
        )


def register():
    waiting.register(still_free)
