"""'Ask the provider': messages between a member and the unit of an offer (owner, 2026-12-20, P15.T25).

Only the member and the unit's workers can read a conversation. A member may also choose to show a phone number or
email on their offers, to members only; it is kept with their encrypted personal data (HF-14).
"""

from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit
from apps.core.notify import notify
from apps.units import services as unit_services

from .models import Conversation, Message
from .services import MarketError

MAX_TEXT = 2000


def can_read(member, conversation) -> bool:
    if member is None:
        return False
    return conversation.member_id == member.pk or unit_services.is_worker(member, conversation.offer.unit)


def conversation_for(member, offer):
    """The member's conversation about this offer, or None."""
    return Conversation.objects.filter(offer=offer, member=member).first()


def send(member, offer=None, conversation=None, text="") -> Message:
    """Write a message. A member starts (or continues) a conversation about an offer; the unit's workers answer."""
    text = (text or "").strip()
    if not text:
        raise MarketError(_("Please write a message."))
    if len(text) > MAX_TEXT:
        raise MarketError(_("Please keep a message under %(n)s characters.") % {"n": MAX_TEXT})
    if member.deleted or member.status not in ("member", "former"):
        raise MarketError(_("Only members can write messages. Please finish joining first."))
    with transaction.atomic():
        if conversation is None:
            if unit_services.is_worker(member, offer.unit):
                raise MarketError(_("This is your own unit's offer."))
            conversation, _created = Conversation.objects.get_or_create(offer=offer, member=member)
        conversation = (
            Conversation.objects.select_for_update()
            .select_related("offer__unit", "offer__item")
            .get(pk=conversation.pk)
        )
        if not can_read(member, conversation):
            raise MarketError(_("This conversation is not yours."))
        message = Message.objects.create(conversation=conversation, author=member, text=text)
        conversation.last_message_at = timezone.now()
        conversation.save(update_fields=["last_message_at"])
        audit.record(member.number, "message.sent", message)
    _tell_the_other_side(member, conversation)
    return message


def _tell_the_other_side(author, conversation):
    url = reverse("market:conversation", args=[conversation.pk])
    item = conversation.offer.item.name
    if author.pk == conversation.member_id:
        text = _("%(name)s sent a message about %(item)s.") % {"name": author.display_name, "item": item}
        for w in unit_services.workers(conversation.offer.unit):
            notify(w.member, text, url)
    else:
        text = _("%(unit)s answered about %(item)s.") % {"unit": conversation.offer.unit.name, "item": item}
        notify(conversation.member, text, url)


def conversations_of(member):
    """The member's own conversations and those of the units they work in, newest first."""
    from django.db.models import Q

    units = member.unit_memberships.filter(left_at__isnull=True).values("unit_id")
    return (
        Conversation.objects.filter(Q(member=member) | Q(offer__unit_id__in=units))
        .select_related("offer__item", "offer__unit", "member")
        .order_by("-last_message_at", "-id")
    )


def offer_contacts(offer, viewer):
    """The contacts the unit's workers chose to show on their offers, for a logged-in member; nobody else sees them."""
    from apps.members.services import get_private

    if viewer is None or viewer.deleted or viewer.status not in ("member", "former"):
        return []
    found = []
    for w in unit_services.workers(offer.unit).select_related("member"):
        if not w.member.show_offer_contact:
            continue
        contact = (get_private(w.member).get("offer_contact") or "").strip()
        if contact:
            found.append((w.member.display_name, contact))
    return found
