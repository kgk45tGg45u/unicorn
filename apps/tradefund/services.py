"""Holders (docs/07 section 2). The app never moves money (HF-12): it records what people confirm."""

from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit
from apps.core.money import cur
from apps.core.words import money
from apps.members import services as member_services
from apps.members.models import ContractTemplate

from . import fx
from .models import FundEntry, Holder


class FundError(ValueError):
    """Something the fund cannot do. The message is plain words for the member."""


def agreement():
    return ContractTemplate.objects.filter(kind="holder_agreement", is_current=True).first()


def is_holder(member) -> bool:
    return Holder.objects.filter(member=member, status__in=(Holder.ACTIVE, Holder.PAUSED, Holder.LEAVING)).exists()


def become_holder(member, currency, iban, bic="", bank_name="", separate_account=True, iban_shown_to_donors=False):
    """A verified member signs the holder agreement and gives the account number (stored encrypted)."""
    if not member_services.is_verified(member):  # HF-13
        raise FundError(_("Only members can keep euros for all of us. You can do it as soon as you are one."))
    currency = (currency or "").upper()
    if len(currency) != 3:
        raise FundError(_("Please choose the money of your account."))
    iban = "".join((iban or "").split()).upper()
    if len(iban) < 8:
        raise FundError(_("Please write the account number of the account for the euros."))
    template = agreement()
    if template is None:
        raise FundError(_("This is not ready yet. Please try again another day."))
    with transaction.atomic():
        holder = Holder.objects.select_for_update().filter(member=member).first()
        if holder is not None and holder.status != Holder.LEFT:
            raise FundError(_("You are a euro keeper already."))
        member_services.sign(member, template, "click", {"context": "holder"})
        member_services.set_private(member, iban=iban, bic=(bic or "").strip(), bank_name=(bank_name or "").strip())
        if holder is None:
            holder = Holder.objects.create(
                member=member,
                currency=currency,
                separate_account=bool(separate_account),
                iban_shown_to_donors=bool(iban_shown_to_donors),
            )
        else:  # a former holder starts again
            holder.status = Holder.ACTIVE
            holder.currency = currency
            holder.separate_account = bool(separate_account)
            holder.iban_shown_to_donors = bool(iban_shown_to_donors)
            holder.left_at = None
            holder.save()
        from . import trust

        if not holder.trust_events.exists():
            trust.start(holder)
        audit.record(member.number, "holder.joined", holder, currency=currency)
        return holder


# --- Leaving: a holder hands over their part first (docs/07 section 2) ---


def hand_over(holder):
    """Create payment requests that pass the holder's whole part to holders with room. Safe to run again: it only
    places what is not yet asked for. The status becomes `leaving`; when all are confirmed it becomes `left`."""
    from . import books, payers, payments, trust
    from .models import PaymentRequest

    with transaction.atomic():
        holder = Holder.objects.select_for_update().get(pk=holder.pk)
        if holder.status in (Holder.LEFT,):
            raise FundError(_("You are no euro keeper any more."))
        amount_held = books.holding(holder)
        pending = sum(
            (
                p.amount
                for p in PaymentRequest.objects.filter(payer=holder, purpose="handover", status__in=PaymentRequest.OPEN)
            ),
            Decimal(0),
        )
        if amount_held <= 0:
            holder.status, holder.left_at = Holder.LEFT, timezone.now()
            holder.save(update_fields=["status", "left_at"])
            return []
        reserve = books.reserve(holder)
        if reserve > 0:  # the loss reserve moves with the euros; the receivers mark it again
            books.post_fund(holder, "reserve_unmark", reserve, _("All euros are passed on."), "internal", ref=holder)
        left = amount_held - pending
        created = []
        receivers = sorted(
            (
                h
                for h in Holder.objects.filter(status=Holder.ACTIVE, currency=holder.currency).exclude(pk=holder.pk)
                if trust.room_eur(h) > 0
            ),
            key=lambda h: -trust.room_eur(h),
        )
        for target in receivers:
            if left <= 0:
                break
            room = cur(fx.from_eur(trust.room_eur(target), target.currency))
            part = min(left, room, payers.available(holder))
            if part <= 0:
                continue
            created.append(
                payments.request_payment(
                    payer=holder,
                    amount=part,
                    currency=holder.currency,
                    reason_kind="internal",
                    payee_holder=target,
                    description=_("Euros passed on to another euro keeper."),
                    purpose="handover",
                )
            )
            left -= part
        holder.status = Holder.LEAVING
        holder.save(update_fields=["status"])
        audit.record(holder.member.number, "holder.hand_over", holder, requests=len(created), unplaced=str(left))
        return created


def _handover_confirmed(payment):
    """When the last request of a handover is confirmed, the holder has left and the reserve is marked again."""
    from . import books, trust
    from .models import PaymentRequest

    if payment.purpose != "handover":
        return
    holder = Holder.objects.select_for_update().get(pk=payment.payer_id)
    if (
        books.holding(holder) > 0
        or PaymentRequest.objects.filter(payer=holder, purpose="handover", status__in=PaymentRequest.OPEN).exists()
    ):
        return
    holder.status, holder.left_at = Holder.LEFT, timezone.now()
    holder.save(update_fields=["status", "left_at"])
    audit.record(holder.member.number, "holder.left", holder)
    moved = FundEntry.objects.filter(
        holder=holder, kind="reserve_unmark", ref_type="holder", ref_id=str(holder.pk)
    ).aggregate(t=Sum("amount"))["t"]
    if moved:  # the loss reserve that went with the euros is marked again on the receivers
        trust.mark_reserve_amount(
            moved, holder.currency, ("holder", holder.pk), _("Other euro keepers have the part for losses now.")
        )
    trust.notify_holder(holder, _("You have passed on all the euros. Thank you!"), "/fund/me/")


def vanished(holder, why):
    """A holder disappeared with the group's euros: the score goes to zero and the loss reserve covers the amount."""
    from . import trust

    with transaction.atomic():
        holder = Holder.objects.select_for_update().get(pk=holder.pk)
        trust.record(holder, "left_without_handover", note=why)
        entry = trust.write_off(holder, why)
        holder.status, holder.left_at = Holder.LEFT, timezone.now()
        holder.save(update_fields=["status", "left_at"])
        audit.record("system", "holder.vanished", holder, written_off=str(entry.amount) if entry else "0")
        return entry


def _leave_check(member):
    """A holder who still holds euros must hand them over before leaving or deleting the account."""
    from . import books

    holder = Holder.objects.filter(member=member).exclude(status=Holder.LEFT).first()
    if holder is None:
        return []
    held = books.holding(holder)
    if held > 0:
        return [
            _(
                "You still have %(amount)s that belong to all of us. Please pass them on first, on "
                "the page “The euros I keep”."
            )
            % {"amount": money(held, holder.currency)}
        ]
    return []


def _left_unicorn(member):
    """Whoever leaves Unicorn keeps no euros for it any more. The check before makes sure that none are left."""
    for holder in Holder.objects.filter(member=member).exclude(status=Holder.LEFT):
        holder.status, holder.left_at = Holder.LEFT, timezone.now()
        holder.save(update_fields=["status", "left_at"])


def register():
    from apps.members import services as member_services

    from . import payments

    if _leave_check not in member_services.LEAVE_CHECKS:
        member_services.LEAVE_CHECKS.append(_leave_check)
    if _left_unicorn not in member_services.LEAVE_STEPS:
        member_services.LEAVE_STEPS.append(_left_unicorn)
    if _handover_confirmed not in payments.CONFIRMED_HOOKS:
        payments.CONFIRMED_HOOKS.append(_handover_confirmed)


# --- What the outside shop asks of the fund (docs/07 section 6) ---


def record_setaside(holder, amount, currency, reason, ref=None):
    """A confirmed outside sale: the set-aside enters the seller's holding, a share becomes loss reserve, and any
    excess above the holder's cap is asked to move on. `amount` is in `currency`; it is converted to the holder's."""
    from . import books, trust

    if holder.status != Holder.ACTIVE:
        raise FundError(_("The person who sells is no euro keeper at the moment."))
    amount = (
        cur(fx.from_eur(fx.to_eur(amount, currency), holder.currency)) if currency != holder.currency else cur(amount)
    )
    with transaction.atomic():
        entry = books.post_fund(holder, "setaside", amount, reason, "internal", ref=ref)
        trust.mark_reserve(
            amount, holder.currency, ("setaside", entry.pk), _("Kept for losses, from the part for everyone")
        )
        trust.move_excess()
        return entry


def reverse_setaside(holder, amount, currency, reason, ref=None):
    """A refund: the set-aside is taken out of the holding again (the tax reserve stays with the seller)."""
    from . import books, trust

    amount = (
        cur(fx.from_eur(fx.to_eur(amount, currency), holder.currency)) if currency != holder.currency else cur(amount)
    )
    try:
        with transaction.atomic():
            trust.release_reserve(
                amount, holder.currency, holder, _("Not kept for losses any more: the customer got the money back")
            )
            return books.post_fund(holder, "correction", -amount, reason, "internal", ref=ref)
    except books.BooksError:
        raise FundError(
            _("The part for everyone is used already or lies with somebody else, so it cannot be taken back.")
        ) from None
