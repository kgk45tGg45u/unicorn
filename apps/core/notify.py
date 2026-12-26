"""Tell a member something: a note under the bell, and an email when they asked for it or it matters."""

from django.conf import settings
from django.core import mail
from django.utils import timezone
from django.utils.text import Truncator
from django.utils.translation import gettext as _


def seen(member, url):
    """The member opened the page: its notes under the bell are read."""
    from apps.tickets.models import Notification

    Notification.objects.filter(member=member, url=url, read_at__isnull=True).update(read_at=timezone.now())


def _letter(member, text, url) -> tuple[str, str]:
    """The email: what it is about as its title, then the whole text and where to go."""
    about = Truncator(" ".join(str(text).split())).chars(70)
    parts = [_("Hello %(name)s!") % {"name": member.display_name}, str(text)]
    if url:
        parts.append(_("Open it here: %(link)s") % {"link": f"{settings.SITE_URL}{url}"})
    parts.append(_("On the page “Me” you choose whether you get everything by email, or only what needs you."))
    return about, "\n\n".join(parts)


def notify(member, text, url="", email=False):
    """Create a notification. Plain text only. Sends an email if `email` is true or the member chose it."""
    from apps.tickets.models import Notification

    note = Notification.objects.create(member=member, text=text[:300], url=url)
    wants_mail = email or member.email_all_notifications
    if wants_mail and not member.deleted and member.status in ("member", "former"):
        about, letter = _letter(member, text, url)
        mail.send_mail(about, letter, None, [member.user.email])
    return note
