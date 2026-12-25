"""Helping somebody who does not use a computer: what still needs this member (P15.T31)."""

from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.waiting import ME, Waiting

from . import assist_services as svc


def helping(member):
    url = reverse("members:assist")
    for c in svc.consents_about(member):
        if not svc.is_active(c) and c.paper_copy_id is None:
            yield Waiting(
                _("%(who)s wants to do things for you") % {"who": c.helper.display_name},
                url,
                _("Read what it is about, then sign it or say no."),
                ME,
                "heart",
                do=_("Read"),
            )
    if member.is_identity_helper:
        for c in svc.waiting_for_witness(member):
            words = {"who": c.member.display_name, "helper": c.helper.display_name}
            yield Waiting(
                _("Did %(who)s really sign this paper?") % words,
                url,
                _("%(helper)s wants to help them. Ask %(who)s, then confirm it.") % words,
                ME,
                "eye",
                do=_("Answer"),
            )


def register():
    waiting.register(helping)
