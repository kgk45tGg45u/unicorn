"""Orders from people outside Unicorn that need the seller (P15.T31)."""

from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.waiting import WORK, Waiting
from apps.market.models import OrderLine
from apps.market.templatetags.market_tags import qty

from . import services


def sales(member):
    rows = OrderLine.objects.filter(seller=member, order__kind="outside").select_related("offer__item", "order")
    for line in rows.filter(status__in=("placed", "ready", "from_stock")):
        things = f"{qty(line.quantity)} × {line.offer.item.name}"
        if line.order.paid_at is None:
            title = _("Did the euros arrive for %(things)s?") % {"things": things}
            text = _("Look in your bank account for %(ref)s.") % {"ref": services.reference_of(line.order)}
            word = _("Answer")
        elif line.status in ("ready", "from_stock"):
            title = _("Hand over %(things)s to your outside customer") % {"things": things}
            text, word = _("Press the button when they have it."), _("Look at it")
        else:
            continue
        yield Waiting(title, reverse("outside:seller"), text, WORK, "euro", do=word)


def register():
    waiting.register(sales)
