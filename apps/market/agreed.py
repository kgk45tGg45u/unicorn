"""What is agreed already when an offer changes or leaves the market (owner, 2026-12-25, P15.T36).

Ordered things, agreed jobs and booked dates stay as they were agreed: the price is fixed when they are ordered (HF-3).
A job carries its own hours, its way and its price. A date in the calendar takes its length, its places and the way from
the offer, so those cannot change while somebody has booked one; dates that nobody booked follow the change.
"""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.catalogue import services as catalogue
from apps.core.notify import notify
from apps.core.templatetags.ui_tags import day

from .models import Booking, InputRequest, Job, OrderLine, ServiceSlot, StandingOrder

A_DATE = {"duration_minutes", "capacity", "travel_minutes", "place"}  # what a date in the calendar takes from the offer
NOT_OVER = ("booked", "performed", "disputed")
ON_THE_WAY = (
    OrderLine.PLACED, OrderLine.FROM_STOCK, OrderLine.IN_PRODUCTION, OrderLine.READY, OrderLine.HANDED_OVER
)  # fmt: skip


def _booked_dates(offer):
    return ServiceSlot.objects.filter(offer=offer, bookings__status__in=NOT_OVER).order_by("-starts_at")


def change_check(offer, changed) -> list:
    """Why the times and the place of an offer cannot change now."""
    if not offer.is_service or offer.is_job or not A_DATE & set(changed):
        return []
    last = _booked_dates(offer).first()
    if last is None:
        return []
    return [
        _(
            "People have booked dates already, and for them everything stays as agreed. You can change this when these "
            "dates are over and confirmed (the last one is %(day)s). Or offer it as something new."
        )
        % {"day": day(last.starts_at)}
    ]


def follow(offer, changed):
    """The dates that nobody has booked get the new length and the new number of places."""
    if not offer.is_service or offer.is_job or not A_DATE & set(changed):
        return
    for slot in ServiceSlot.objects.filter(offer=offer, status="open", starts_at__gt=timezone.now()):
        slot.ends_at = slot.starts_at + timedelta(minutes=offer.duration_minutes)
        slot.capacity_left = offer.capacity
        slot.save(update_fields=["ends_at", "capacity_left"])


def tell_standing_orders(offer):
    """Whoever gets this again and again hears that it stops for now."""
    text = _(
        "“%(what)s” from %(unit)s is out of the market for now. Your order that repeats waits until it is back. You "
        "can also end it."
    ) % {"what": offer.item.name, "unit": offer.unit.name}
    for order in StandingOrder.objects.filter(offer=offer, status="active").select_related("member"):
        notify(order.member, text, reverse("market:my_orders"), email=True)


def still_open(offer) -> list:
    """What is agreed and not finished yet, in a few words each: "2 orders", "1 job"."""
    jobs = Job.objects.filter(offer=offer, status__in=["asked", "proposed", "booked", "done", "disputed"]).count()
    orders = OrderLine.objects.filter(offer=offer, status__in=ON_THE_WAY).count()
    places = Booking.objects.filter(slot__offer=offer, status__in=NOT_OVER).count()
    others = InputRequest.objects.filter(supplier_offer=offer, status__in=["open", "confirmed", "delivered"]).count()
    return [
        text % {"n": n}
        for n, text in (
            (orders, ngettext("%(n)s order", "%(n)s orders", orders)),
            (jobs, ngettext("%(n)s job", "%(n)s jobs", jobs)),
            (places, ngettext("%(n)s booked place", "%(n)s booked places", places)),
            (others, ngettext("%(n)s time for another workplace", "%(n)s times for other workplaces", others)),
        )
        if n
    ]


def register():
    for hooks, function in (
        (catalogue.CHANGE_CHECKS, change_check),
        (catalogue.CHANGED_HOOKS, follow),
        (catalogue.TAKEN_OUT_HOOKS, tell_standing_orders),
    ):
        if function not in hooks:
            hooks.append(function)
