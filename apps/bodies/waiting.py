"""What waits in the unions and councils a member belongs to (P15.T31)."""

from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.waiting import DECIDE, Waiting


def for_me(member):
    from .views import my_bodies

    for row in my_bodies(member)["waiting"]:
        yield Waiting(row["text"], row["url"], _("Read it and answer."), DECIDE, "people", do=_("Answer"))


def register():
    waiting.register(for_me)
