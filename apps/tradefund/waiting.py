"""Payments and purchases with the shared euros that need this member (P15.T31). The app moves no money (HF-12)."""

from django.db.models import Q
from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import waiting
from apps.core.templatetags.ui_tags import day
from apps.core.waiting import ME, WORK, Waiting, start_of

from . import payments, purchases
from .models import PaymentRequest, PurchaseRequest


def to_pay(member):
    rows = PaymentRequest.objects.filter(payer__member=member, status__in=("requested", "overdue", "received"))
    for p in rows.select_related("payer", "payee_holder__member", "payee_member", "payee_external"):
        words = {"sum": f"{p.amount} {p.currency}", "who": payments.payee_label(p), "day": day(p.due_date)}
        yield Waiting(
            _("Please pay %(sum)s to %(who)s") % words,
            reverse("tradefund:pay_detail", args=[p.pk]),
            _("Until %(day)s. Pay from your bank, then say here that you did.") % words,
            ME,
            "euro",
            start_of(p.due_date),
            do=_("Look at it"),
        )


def to_confirm(member):
    rows = PaymentRequest.objects.filter(status="sent").select_related("payee_holder__member", "payee_member", "ticket")
    rows = rows.filter(
        Q(payee_holder__member=member) | Q(payee_member=member) | Q(confirmer=member) | Q(ticket__author=member)
    )
    for p in rows:
        if payments.can_confirm_receipt(p, member):
            yield Waiting(
                _("Did %(sum)s arrive?") % {"sum": f"{p.amount} {p.currency}"},
                reverse("tradefund:pay_detail", args=[p.pk]),
                _("Look at your bank account, then say yes here."),
                ME,
                "euro",
                do=_("Answer"),
            )


def shopping(member):
    rows = PurchaseRequest.objects.filter(buyer__member=member, funded=True, status__in=("approved", "paying"))
    for p in rows:
        yield Waiting(
            _("Buy this: %(what)s") % {"what": p.description},
            reverse("tradefund:purchase_detail", args=[p.pk]),
            _("Then take a photo of the bill and write down the price."),
            WORK,
            "euro",
            do=_("Look at it"),
        )
    units = member.unit_memberships.filter(left_at__isnull=True).values("unit_id")
    rows = PurchaseRequest.objects.filter(status="bought").select_related("deliver_to_unit")
    for p in rows.filter(Q(deliver_to_member=member) | Q(deliver_to_unit__in=units) | Q(requester=member)):
        if purchases.can_confirm_delivery(p, member):
            yield Waiting(
                _("Did it arrive: %(what)s?") % {"what": p.description},
                reverse("tradefund:purchase_detail", args=[p.pk]),
                _("Say yes when you have it."),
                WORK,
                "box",
                do=_("Answer"),
            )


def register():
    waiting.register(to_pay)
    waiting.register(to_confirm)
    waiting.register(shopping)
