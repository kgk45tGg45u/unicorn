from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from apps.catalogue.models import Offer
from apps.core.decorators import sensitive_action
from apps.core.ratelimit import rate_limited
from apps.core.words import plain
from apps.market.models import Order, OrderLine
from apps.units import services as unit_services

from . import invoices, services
from .forms import CheckoutForm, SellerForm
from .models import Invoice


def shop(request):
    return render(request, "outside/shop.html", {"offers": services.shop_offers()})


def consumer_info(request):
    return render(request, "outside/consumer_info.html", {})


@rate_limited("shop", "security.shop_orders_per_ip_per_hour", 3600, per="ip")
def checkout(request, pk):
    offer = next((o for o in services.shop_offers() if o.pk == pk), None)
    if offer is None:
        raise Http404
    profile = services.active_seller(offer.outside_seller)
    form = CheckoutForm(request.POST or None)
    if form.is_valid():
        d = form.cleaned_data
        delivery = None
        if d["delivery"] == "deliver":
            delivery = {"mode": "deliver", "postcode": d["postcode"], "country": d["country"]}
        try:
            order = services.place_outside_order(
                offer, d["quantity"], d["name"], d["email"], d["address"], d["country"], d["read_info"], d["consent"],
                delivery=delivery,
            )  # fmt: skip
            return redirect("outside:order", token=order.public_token)
        except services.OutsideError as e:
            form.add_error(None, str(e))
    return render(request, "outside/checkout.html", {"offer": offer, "profile": profile, "form": form})


def received(request, token):
    order = _order_by_token(token)
    if request.method == "POST":
        try:
            services.customer_received(order)
            messages.success(request, _("Thank you. We are glad it arrived."))
        except services.OutsideError as e:
            messages.error(request, str(e))
    return redirect("outside:order", token=token)


def _order_by_token(token):
    return get_object_or_404(Order, public_token=token, kind="outside")


def order_page(request, token):
    order = _order_by_token(token)
    line = order.lines.select_related("offer__item", "offer__unit", "seller").get()
    profile = services.active_seller(line.seller) or getattr(line.seller, "seller_profile", None)
    return render(
        request,
        "outside/order.html",
        {
            "order": order,
            "line": line,
            "profile": profile,
            "reference": services.reference_of(order),
            "total": services.total_of(line),
            "iban": services.seller_iban(profile) if profile else "",
            "can_withdraw": services.withdrawal_open(order),
            "invoice": getattr(order, "invoice", None),
            "shipment": order.shipments.first(),
        },
    )


def withdraw(request, token):
    order = _order_by_token(token)
    if request.method == "POST":
        try:
            services.request_withdrawal(order)
            messages.success(request, _("Thank you. The seller gets a message and gives you your money back."))
        except services.OutsideError as e:
            messages.error(request, str(e))
        return redirect("outside:order", token=token)
    return render(request, "outside/withdrawal.html", {"order": order, "open": services.withdrawal_open(order)})


def _invoice_response(request, invoice):
    return render(
        request,
        "outside/invoice.html",
        {
            "invoice": invoice,
            "customer": invoices.customer_of(invoice),
            "seller": invoice.seller.seller_profile,
            "address": __import__("apps.members.crypto", fromlist=["x"])
            .system_decrypt(invoice.seller.seller_profile.trader_address_enc)
            .decode(),
        },
    )


def customer_invoice(request, token):
    order = _order_by_token(token)
    invoice = getattr(order, "invoice", None)
    if invoice is None:
        raise Http404
    return _invoice_response(request, invoice)


@login_required
def seller_invoice(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk, seller=request.member)
    return _invoice_response(request, invoice)


def _share(p):
    """The part for the taxes: typed as a percentage, kept as a share."""
    typed = p.get("percent")
    if typed is None:
        return p.get("share", "")
    try:
        return Decimal(typed.replace("%", "").replace(",", ".").strip()) / 100
    except InvalidOperation:
        return ""  # the service says what is asked for


@login_required
@sensitive_action(allow_get=True)
def seller_area(request):
    member = request.member
    profile = services.active_seller(member)
    begin = SellerForm(request.POST if request.POST.get("do") == "activate" else None)
    if request.method == "POST" and (not begin.is_bound or begin.is_valid()):
        p = request.POST
        try:
            do = p.get("do")
            if do == "activate":
                d = begin.cleaned_data
                services.activate_seller(
                    member, d["trader_name"], d["address"], d["small_business"], d["vat_id"], None, d["show_iban"]
                )
                messages.success(request, _("Done. You can sell to people outside Unicorn now."))
            elif do == "tax":
                services.change_tax_reserve(member, _share(p), p.get("reason", ""))
                messages.success(request, _("Done. From now on you keep this part for your taxes."))
            elif do == "paid":
                order = get_object_or_404(Order, pk=p.get("order"), kind="outside")
                services.confirm_customer_payment(order, member, p.get("amount", ""))
                messages.success(request, _("Thank you. Now it can be made."))
            elif do == "deliver":
                services.deliver(get_object_or_404(OrderLine, pk=p.get("line")), member)
                messages.success(request, _("Thank you. It is written down."))
            elif do == "refund":
                services.refund_order(get_object_or_404(Order, pk=p.get("order")), member, p.get("reason", ""))
                messages.success(request, _("Written down: the customer gets the money back."))
            elif do == "courier_rates":
                from apps.logistics.models import CourierOffer

                co = get_object_or_404(CourierOffer, pk=p.get("courier_offer"))
                services.set_courier_rates(member, co, p.get("base", ""), p.get("per_km", ""), member)
                messages.success(request, _("Done. People outside Unicorn can now pay in euros for bringing things."))
            elif do == "offer":
                offer = get_object_or_404(Offer, pk=p.get("offer"))
                result = services.propose_outside_offer(
                    member, offer, p.get("price", ""), p.get("currency", "EUR"), member
                )
                messages.success(
                    request,
                    _("Done.") if isinstance(result, Offer) else _("Your colleagues are asked now."),
                )
        except (services.OutsideError, unit_services.UnitError) as e:
            messages.error(request, str(e))
        return redirect("outside:seller")
    lines = (
        OrderLine.objects.filter(seller=member, order__kind="outside")
        .select_related("offer__item", "order")
        .order_by("-id")[:30]
    )
    unit_ids = unit_services.UnitMembership.objects.filter(member=member, left_at__isnull=True).values("unit_id")
    from apps.logistics.models import CourierOffer
    from apps.tradefund import services as fund

    return render(
        request,
        "outside/seller.html",
        {
            "begin": begin,
            "is_holder": fund.is_holder(member),
            "percent": plain(profile.tax_reserve_share * 100) if profile else "",
            "courier_offers": CourierOffer.objects.filter(offer__unit_id__in=unit_ids).select_related("offer__unit"),
            "profile": profile,
            "lines": [
                {
                    "line": line,
                    "total": services.total_of(line),
                    "ref": services.reference_of(line.order),
                    "unpaid": line.order.paid_at is None and line.status != "cancelled",
                    "ready": line.order.paid_at is not None and line.status in ("ready", "from_stock"),
                    "invoice": getattr(line.order, "invoice", None),
                }
                for line in lines
            ],
            "offers": Offer.objects.filter(unit_id__in=unit_ids, status="active", item__kind="product"),
        },
    )
