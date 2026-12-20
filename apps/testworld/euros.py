"""How fake people handle euros (P15.T16): holders, outside sales, payment requests, purchases, donations.

The app never moves money (HF-12): it records what payer and receiver confirm. So do the fake people. Their account
numbers are made up and plainly not real (`DE00TEST…`), outside customers live at an `.invalid` address, and the
seller's address is the German placeholder street.
"""

import random
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Q
from django.utils.translation import gettext as _

from . import people, trades
from .engine import chance, who

D = Decimal

# A one-pixel picture as a receipt: the app only needs a file of an allowed type.
RECEIPT_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
)
SHOPS = ["Baumarkt am Ring", "Großhandel Nord", "Bio-Großhandel", "Online-Shop", "Wochenmarkt", "Werkstattbedarf"]


def quantity_text(value) -> str:
    """200, 0.25 or 1.5: never 2E+2."""
    return format(value.normalize(), "f")


def fake_iban(number) -> str:
    """Plainly not a real account: German IBANs have digits only, and no check digits of 00."""
    return f"DE00TEST{number:014d}"


def _identity_number(person):
    return person.twin_of.number if person.twin_of_id else person.number


def _holder(member):
    from apps.tradefund.models import Holder

    return Holder.objects.filter(member=member, status=Holder.ACTIVE).first()


# --- Turns ---


def duties(ctx, person):
    """Payment requests to confirm, outside orders to take care of, purchases to buy or receive."""
    confirm_payments(ctx, person)
    outside_orders(ctx, person)
    purchases(ctx, person)


def holder_initiative(ctx, person):
    """Holders hold euros for the group; makers among them also sell outside."""
    member = person.member
    if _holder(member) is None:
        if person.notes.get("holder_tries", 0) < 3 and chance(ctx, 0.5):
            become_holder(ctx, person)
        return
    if chance(ctx, 0.04):
        donate(ctx, person)
    if person.offers == "product":
        sell_outside(ctx, person)


# --- Holders ---


def holding_currency(member) -> str:
    """Members abroad hold their own currency once the app has its exchange rate (fetched daily from the ECB);
    until then they choose euros, as the page would advise them."""
    from apps.tradefund.models import FxRate

    currency = (member.currency or "EUR").upper()
    return currency if currency == "EUR" or FxRate.objects.filter(currency=currency).exists() else "EUR"


def become_holder(ctx, person):
    from apps.tradefund import services as fund

    person.notes["holder_tries"] = person.notes.get("holder_tries", 0) + 1
    member = person.member
    ctx.act(
        person,
        "become_holder",
        lambda: fund.become_holder(member, holding_currency(member), fake_iban(_identity_number(person))),
        ok=_("%(who)s signed the holder agreement and holds euros for the group now.") % {"who": who(person)},
        what=_("become a holder"),
    )


def donate(ctx, person):
    from apps.tradefund import donations

    holder = _holder(person.member)
    amount = D(ctx.rng.choice([20, 25, 50, 100]))
    ctx.act(
        person,
        "donation",
        lambda: donations.record_own_donation(holder, amount),
        ok=_("%(who)s gave %(amount)s %(cur)s of their own into the trade fund.")
        % {"who": who(person), "amount": amount, "cur": holder.currency},
        what=_("record a donation"),
    )


# --- Selling outside ---


def sell_outside(ctx, person):
    """A maker who holds euros sells their product in the outside shop."""
    from apps.outside import services as outside

    from .work import my_offer

    offer = my_offer(person)
    if offer is None or offer.status != "active" or offer.is_service or offer.sold_outside:
        return
    member, trade = person.member, trades.BY_KEY.get(person.trade)
    if trade is None or not trade.outside_price:
        return
    if outside.active_seller(member) is None:
        me = people.identity(ctx.world.seed, _identity_number(person))
        address = f"Musterstraße {person.number}, {me.postcode} {me.town}"
        if (
            ctx.act(
                person,
                "become_seller",
                lambda: outside.activate_seller(member, f"{me.first} {me.last}", address),
                ok=_("%(who)s signed the outside seller terms.") % {"who": who(person)},
                what=_("start selling outside"),
            )
            is None
        ):
            return
    ctx.act(
        person,
        "sell_outside",
        lambda: outside.propose_outside_offer(member, offer, D(trade.outside_price), "EUR", member),
        ok=_("%(who)s puts '%(item)s' in the outside shop for %(price)s EUR.")
        % {"who": who(person), "item": offer.item.name, "price": trade.outside_price},
        what=_("sell an offer outside"),
    )


def outside_customers(ctx):
    """People outside Unicorn find the shop and order. They pay the seller directly, as with any outside sale."""
    from apps.catalogue.models import Offer
    from apps.outside import services as outside

    for offer in Offer.objects.filter(sold_outside=True, status="active").select_related("item")[:20]:
        if not chance(ctx, 0.2):
            continue
        rng = random.Random(f"{ctx.world.seed}:customer:{ctx.step.number}:{offer.pk}")
        first, last = rng.choice(people.FIRST_NAMES), rng.choice(people.LAST_NAMES)
        number = rng.randint(1000, 9999)
        quantity = D(rng.choice([1, 1, 2]))
        ctx.act(
            None,
            "outside_order",
            lambda offer=offer, quantity=quantity, first=first, last=last, number=number: outside.place_outside_order(
                offer,
                quantity,
                f"{first} {last}",
                f"customer.{number}@outside-customer.invalid",
                f"Musterstraße {number % 200 + 1}, 10115 Berlin",
                "DE",
                read_info=True,
                consent=True,
            ),
            ok=_("An outside customer ordered %(qty)s '%(item)s' in the outside shop.")
            % {"qty": quantity, "item": offer.item.name},
            what=_("order in the outside shop"),
        )


def outside_orders(ctx, person):
    """The seller confirms the customer's payment (the set-aside reaches the trade fund) and hands the product over."""
    from apps.market.models import Order, OrderLine
    from apps.outside import services as outside

    member = person.member
    for order in Order.objects.filter(kind="outside", paid_at__isnull=True, lines__seller=member).distinct()[:3]:
        line = order.lines.first()
        if line is None or line.status == "cancelled" or (person.lazy and chance(ctx, 0.5)):
            continue
        amount = outside.total_of(line)
        ctx.act(
            person,
            "customer_paid",
            lambda order=order, amount=amount: outside.confirm_customer_payment(order, member, amount),
            ok=_("%(who)s confirmed that an outside customer paid %(amount)s %(cur)s.")
            % {"who": who(person), "amount": amount, "cur": line.currency},
            what=_("confirm an outside customer's payment"),
        )
    for line in OrderLine.objects.filter(
        order__kind="outside", seller=member, status__in=(OrderLine.READY, OrderLine.FROM_STOCK)
    ).select_related("offer__item")[:3]:
        ctx.act(
            person,
            "outside_delivery",
            lambda line=line: outside.deliver(line, member),
            ok=_("%(who)s handed %(qty)s '%(item)s' to an outside customer.")
            % {"who": who(person), "qty": quantity_text(line.quantity), "item": line.offer.item.name},
            what=_("hand over an outside order"),
        )


# --- Payment requests ---


def confirm_payments(ctx, person):
    """Payers say they sent, receivers say it arrived. Lazy ones are late, and sometimes type another amount."""
    from apps.tradefund import payments
    from apps.tradefund.models import PaymentRequest

    member, rng = person.member, ctx.rng
    open_ones = PaymentRequest.objects.filter(status__in=("requested", "overdue", "sent", "received"))
    mine = open_ones.filter(
        Q(payer__member=member) | Q(payee_holder__member=member) | Q(payee_member=member) | Q(confirmer=member)
    ).select_related("payer__member")[:4]
    for pr in mine:
        if person.lazy and chance(ctx, 0.5):
            continue
        amount = pr.amount
        if person.lazy and chance(ctx, 0.15):
            amount = pr.amount + D(rng.choice([1, 10, -1]))  # a slip of the fingers: the amounts will differ
        if pr.payer.member_id == member.pk and pr.sent_amount is None and pr.status != "sent":
            ctx.act(
                person,
                "payment_sent",
                lambda pr=pr, amount=amount: payments.confirm_sent(pr, member, amount),
                ok=_("%(who)s says they sent %(amount)s %(cur)s.")
                % {"who": who(person), "amount": amount, "cur": pr.currency},
                what=_("confirm a payment they sent"),
            )
        elif pr.received_amount is None and pr.status != "received" and payments.can_confirm_receipt(pr, member):
            ctx.act(
                person,
                "payment_received",
                lambda pr=pr, amount=amount: payments.confirm_received(pr, member, amount),
                ok=_("%(who)s says %(amount)s %(cur)s arrived.")
                % {"who": who(person), "amount": amount, "cur": pr.currency},
                what=_("confirm a payment that arrived"),
            )


# --- Buying from outside for the units ---


def ask_the_fund(ctx, person):
    """A maker whose recipe needs something bought outside asks the trade fund to buy it."""
    from apps.market.models import PurchaseNeed
    from apps.tradefund import purchases

    from .work import my_unit

    unit = my_unit(person)
    if unit is None or (person.lazy and chance(ctx, 0.5)):
        return
    need = PurchaseNeed.objects.filter(unit=unit, status="open").select_related("item").first()
    if need is None:
        return
    price = max(D("5.00"), need.euro_estimate)
    shop = ctx.rng.choice(SHOPS)
    ctx.act(
        person,
        "ask_fund",
        lambda: purchases.create_purchase(
            person.member,
            _("%(qty)s %(item)s") % {"qty": quantity_text(need.quantity), "item": need.item.name},
            price,
            seller=shop,
            seller_iban=fake_iban(900000 + need.pk),
            unit=unit,
            item=need.item,
            why=_("Needed for the orders of this month."),
            source="recipe_input",
            purchase_need=need,
        ),
        ok=lambda pr: (
            _("%(who)s asked the trade fund to buy %(what)s for about %(price)s EUR (%(status)s).")
            % {"who": who(person), "what": pr.description, "price": price, "status": pr.get_status_display()}
        ),
        what=_("ask the trade fund to buy something"),
    )


def purchases(ctx, person):
    """Holders offer to buy; buyers buy and upload the receipt; receivers confirm the delivery."""
    from apps.members import services as member_services
    from apps.tradefund import purchases as fund_purchases
    from apps.tradefund.models import PurchaseRequest

    member = person.member
    holder = _holder(member)
    if holder is not None:
        wanted = (
            PurchaseRequest.objects.filter(status="approved", pay_method="pooled_to_buyer", buyer__isnull=True)
            .exclude(volunteers__holder=holder)
            .first()
        )
        if wanted is not None and wanted.currency == holder.currency:
            if chance(ctx, 0.4):
                ctx.act(
                    person,
                    "volunteer_buyer",
                    lambda: fund_purchases.volunteer(wanted, member),
                    ok=_("%(who)s offered to buy '%(what)s' for the group.")
                    % {"who": who(person), "what": wanted.description},
                    what=_("offer to buy for the group"),
                )
        for pr in PurchaseRequest.objects.filter(buyer=holder, status="approved", funded=True)[:2]:
            price = (pr.est_price * D(str(ctx.rng.uniform(0.85, 1.0)))).quantize(D("0.01"))

            def buy(pr=pr, price=price):
                receipt = member_services.store_private_file(
                    member, SimpleUploadedFile("receipt.png", RECEIPT_PNG, content_type="image/png"), "receipt"
                )
                return fund_purchases.record_purchase(pr, member, receipt, price)

            ctx.act(
                person,
                "bought",
                buy,
                ok=_("%(who)s bought '%(what)s' for %(price)s EUR and uploaded the receipt.")
                % {"who": who(person), "what": pr.description, "price": price},
                what=_("record a purchase"),
            )
    for pr in (
        PurchaseRequest.objects.filter(status="bought")
        .filter(
            Q(deliver_to_member=member)
            | Q(deliver_to_unit__memberships__member=member, deliver_to_unit__memberships__left_at__isnull=True)
            | Q(requester=member)
        )
        .distinct()[:2]
    ):
        if not fund_purchases.can_confirm_delivery(pr, member):
            continue
        ctx.act(
            person,
            "purchase_delivered",
            lambda pr=pr: fund_purchases.mark_delivered(pr, member),
            ok=_("%(who)s confirmed that '%(what)s' arrived.") % {"who": who(person), "what": pr.description},
            what=_("confirm a delivery"),
        )
