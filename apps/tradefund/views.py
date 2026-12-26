from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.decorators import sensitive_action

from . import payments, purchases, services, trust
from .forms import BILLS, BillForm, DonateForm, HolderForm, IncomeForm, PurchaseForm
from .models import Holder, PaymentRequest, PurchaseRequest, TrustEvent
from .services import FundError


@login_required
@sensitive_action(allow_get=True)
def become_holder(request):
    member = request.member
    if services.is_holder(member):
        return redirect("tradefund:mine")
    form = HolderForm(request.POST or None, initial={"currency": member.currency})
    if form.is_valid():
        d = form.cleaned_data
        try:
            services.become_holder(
                member,
                d["currency"],
                d["iban"],
                d["bic"],
                d["bank_name"],
                separate_account=d["separate_account"],
                iban_shown_to_donors=d["iban_shown_to_donors"],
            )
            messages.success(request, _("Thank you! You are a euro keeper now."))
            return redirect("tradefund:mine")
        except services.FundError as e:
            form.add_error(None, str(e))
    return render(request, "tradefund/become_holder.html", {"template": services.agreement(), "form": form})


def _mine(pr, member):
    """The payer, the receiver and (for an outside payee) the buyer may open a payment."""
    return member is not None and (member.pk == pr.payer.member_id or payments.can_confirm_receipt(pr, member))


@login_required
def pay_list(request):
    member = request.member
    to_pay = PaymentRequest.objects.filter(payer__member=member, status__in=PaymentRequest.OPEN)
    candidates = PaymentRequest.objects.filter(status__in=PaymentRequest.OPEN).select_related(
        "payer__member", "payee_holder__member", "payee_member", "confirmer", "ticket"
    )
    to_confirm = [p for p in candidates if p.payer.member_id != member.pk and payments.can_confirm_receipt(p, member)]
    done = PaymentRequest.objects.filter(payer__member=member).exclude(status__in=PaymentRequest.OPEN)[:20]
    return render(request, "tradefund/pay_list.html", {"to_pay": to_pay, "to_confirm": to_confirm, "done": done})


@login_required
@sensitive_action(allow_get=True)
def pay_detail(request, pk):
    pr = get_object_or_404(PaymentRequest.objects.select_related("payer__member"), pk=pk)
    member = request.member
    if not _mine(pr, member):
        raise Http404
    if request.method == "POST":
        try:
            if request.POST.get("do") == "sent":
                payments.confirm_sent(pr, member, request.POST.get("amount", ""))
                messages.success(request, _("Thank you. The other side is asked whether it arrived."))
            elif request.POST.get("do") == "received":
                payments.confirm_received(pr, member, request.POST.get("amount", ""))
                messages.success(request, _("Thank you. It is written down."))
        except payments.FundError as e:
            messages.error(request, str(e))
        return redirect("tradefund:pay_detail", pk=pk)
    pr.refresh_from_db()
    is_payer = member.pk == pr.payer.member_id
    return render(
        request,
        "tradefund/pay_detail.html",
        {
            "pr": pr,
            "info": payments.instructions(pr, member),
            "is_payer": is_payer,
            "can_send": is_payer and pr.sent_amount is None and pr.status in ("requested", "overdue", "received"),
            "can_receive": payments.can_confirm_receipt(pr, member)
            and pr.received_amount is None
            and pr.status in ("requested", "overdue", "sent"),
        },
    )


@login_required
def trust_page(request):
    holder = Holder.objects.filter(member=request.member).first()
    if holder is None:
        return redirect("tradefund:become_holder")
    annulled = set(TrustEvent.objects.filter(kind="annulled").values_list("ref", flat=True))
    events = [
        {
            "event": e,
            "points": trust.points(e.delta),
            "annulled": f"event:{e.pk}" in annulled,
            "can_contest": trust.can_contest(e),
        }
        for e in holder.trust_events.all().order_by("-id")
    ]
    return render(
        request,
        "tradefund/trust.html",
        {"holder": holder, "score": trust.points(trust.score(holder)), "cap": trust.cap_eur(holder), "events": events},
    )


@login_required
@require_POST
def trust_contest(request, pk):
    holder = get_object_or_404(Holder, member=request.member)
    event = get_object_or_404(TrustEvent, pk=pk, holder=holder)
    try:
        ticket = trust.contest(event, request.member, request.POST.get("why", ""))
        messages.success(request, _("Thank you. The members chosen for this look at it."))
        return redirect("tickets:detail", number=ticket.number)
    except (trust.TrustError, FundError) as e:
        messages.error(request, str(e))
    return redirect("tradefund:trust")


# --- Purchases from outside (P08.T07) ---


@login_required
def purchase_list(request):
    mine = PurchaseRequest.objects.filter(requester=request.member)
    to_buy = PurchaseRequest.objects.filter(buyer__member=request.member, status="approved")
    open_for_buyers = PurchaseRequest.objects.filter(
        status="approved", pay_method="pooled_to_buyer", buyer__isnull=True
    )
    return render(
        request,
        "tradefund/purchase_list.html",
        {
            "mine": mine[:30],
            "to_buy": to_buy,
            "open_for_buyers": open_for_buyers,
            "is_holder": services.is_holder(request.member),
        },
    )


@login_required
def purchase_new(request):
    form = PurchaseForm(request.POST or None)
    if form.is_valid():
        d = form.cleaned_data
        try:
            pr = purchases.create_purchase(
                request.member,
                d["description"],
                d["est_price"],
                currency=d["currency"],
                seller=d["seller"],
                seller_iban=d["seller_iban"],
                why=d["why"],
            )
            messages.success(request, _("Thank you. Members chosen at random decide now. You get a message."))
            return redirect("tradefund:purchase_detail", pk=pr.pk)
        except FundError as e:
            form.add_error(None, str(e))
    return render(request, "tradefund/purchase_new.html", {"form": form})


@login_required
def purchase_detail(request, pk):
    pr = get_object_or_404(PurchaseRequest.objects.select_related("ticket", "buyer__member"), pk=pk)
    member = request.member
    is_buyer = pr.buyer_id is not None and pr.buyer.member_id == member.pk
    offered = pr.buyer_id is None and pr.volunteers.filter(holder__member=member).exists()
    if request.method == "POST":
        do = request.POST.get("do")
        try:
            if do == "volunteer":
                purchases.volunteer(pr, member)
                messages.success(request, _("Thank you! After some days you hear whether you buy it."))
            elif do == "bought":
                upload = request.FILES.get("receipt")
                from apps.members import services as member_services

                try:
                    pf = member_services.store_private_file(member, upload, "receipt") if upload else None
                except member_services.FileRejected as e:
                    raise FundError(str(e)) from None
                purchases.record_purchase(pr, member, pf, request.POST.get("actual_price", "0").replace(",", "."))
                messages.success(request, _("Thank you. It is written down."))
            elif do == "delivered":
                purchases.mark_delivered(pr, member)
                messages.success(request, _("Thank you. It is written down."))
        except (FundError, ArithmeticError) as e:
            messages.error(
                request,
                str(e) if isinstance(e, FundError) else _("Please write the price as a number, for example 12.50."),
            )
        return redirect("tradefund:purchase_detail", pk=pk)
    return render(
        request,
        "tradefund/purchase_detail.html",
        {
            "pr": pr,
            "is_buyer": is_buyer,
            "offered": offered,
            "can_volunteer": services.is_holder(member)
            and not offered
            and pr.status == "approved"
            and pr.pay_method == "pooled_to_buyer"
            and pr.buyer_id is None,
            "can_report_bought": (is_buyer and pr.status == "approved" and pr.funded)
            or (
                pr.pay_method == "holder_pays_seller"
                and pr.status == "bought"
                and pr.requester_id == member.pk
                and not pr.receipt_id
            ),
            "can_deliver": pr.status == "bought" and purchases.can_confirm_delivery(pr, member),
        },
    )


# --- Donations (P08.T08) ---


def donate(request):
    """Anyone may donate: the page picks a holder and shows their account number and the reference."""
    from apps.rules.services import get_param

    from . import donations

    form = DonateForm(request.POST or None, currencies=get_param("tradefund.donation_currencies"))
    context = {"form": form}
    if form.is_valid():
        d = form.cleaned_data
        try:
            donation = donations.pledge(
                d["amount"], d["currency"], donor_member=getattr(request, "member", None), donor_name=d["name"]
            )
            context.update(donation=donation, iban=donations.holder_iban(donation))
        except FundError as e:
            form.add_error(None, str(e))
    return render(request, "tradefund/donate.html", context)


@login_required
def my_donations(request):
    from . import donations

    holder = Holder.objects.filter(member=request.member).first()
    if holder is None:
        return redirect("tradefund:become_holder")
    if request.method == "POST":
        try:
            if request.POST.get("do") == "own":
                donations.record_own_donation(holder, request.POST.get("amount", ""))
                messages.success(request, _("Thank you for your donation!"))
            else:
                donation = get_object_or_404(holder.donations, pk=request.POST.get("donation"))
                donations.confirm_received(donation, request.member, request.POST.get("amount", ""))
                messages.success(request, _("Thank you. It is written down."))
        except FundError as e:
            messages.error(request, str(e))
        return redirect("tradefund:my_donations")
    return render(
        request,
        "tradefund/my_donations.html",
        {
            "holder": holder,
            "pledged": holder.donations.filter(status="pledged"),
            "received": holder.donations.filter(status="received")[:20],
        },
    )


# --- Benefits and the guarantee (P08.T09) ---


@login_required
def benefits_page(request):
    from datetime import date

    from apps.members import services as member_services

    from . import benefits
    from .models import BenefitClaim, GuaranteeClaim

    member, do = request.member, request.POST.get("do", "")
    asked = request.POST if request.method == "POST" and not do else None  # only the question for help with bills
    bills = [BillForm(asked, number=n) for n in range(1, BILLS + 1)]
    income = IncomeForm(asked)
    wrong = []
    if do:
        try:
            if do == "end":
                benefits.end_claim(get_object_or_404(BenefitClaim, pk=request.POST.get("claim"), member=member), member)
                messages.success(request, _("Done. Your bills are not paid any more."))
            elif do == "guarantee":
                month = request.POST.get("month")
                benefits.file_guarantee(
                    member,
                    date.fromisoformat(f"{month}-01") if month else date.today(),
                    request.POST.get("shortfall", ""),
                    request.POST.get("explanation", ""),
                )
                messages.success(request, _("Thank you. Members chosen at random look at it. You get a message."))
        except FundError as e:
            messages.error(request, str(e))
        except (ArithmeticError, ValueError):
            messages.error(request, _("Please look at the numbers again."))
        return redirect("tradefund:benefits")
    if asked is not None and all([form.is_valid() for form in (*bills, income)]):  # every form shows its problems
        try:
            documents = [
                member_services.store_private_file(member, upload, "benefit_document")
                for upload in request.FILES.getlist("documents")
            ]
            wanted = [b for b in (form.bill() for form in bills) if b]
            benefits.file_claim(member, wanted, income.cleaned_data["income"] or 0, documents)
        except (FundError, member_services.FileRejected) as e:
            wrong.append(str(e))
        else:
            messages.success(request, _("Thank you. Members chosen at random look at it. You get a message."))
            return redirect("tradefund:benefits")
    return render(
        request,
        "tradefund/benefits.html",
        {
            "claims": BenefitClaim.objects.filter(member=member),
            "guarantees": GuaranteeClaim.objects.filter(member=member),
            "bills": bills,
            "income": income,
            "wrong": wrong,
            "asked": asked is not None,
            "months": _last_months(12),
        },
    )


def _last_months(n) -> list:
    """The first days of the last n months, this one first."""
    first = timezone.localdate().replace(day=1)
    months = [first]
    while len(months) < n:
        months.append((months[-1] - timedelta(days=1)).replace(day=1))
    return months


# --- The public fund page, my holding, the yearly statement (P08.T11) ---


def fund_public(request):
    from . import public

    return render(request, "tradefund/fund.html", public.public_numbers())


def _holder_page_context(member):
    from . import allocation, books, payers
    from .models import FundEntry

    holder = Holder.objects.filter(member=member).first()
    if holder is None:
        return {"holder": None}
    to_pay = PaymentRequest.objects.filter(payer=holder, status__in=PaymentRequest.OPEN)
    candidates = PaymentRequest.objects.filter(status__in=PaymentRequest.OPEN).exclude(payer=holder)
    to_confirm = [p for p in candidates if payments.can_confirm_receipt(p, member)]
    return {
        "holder": holder,
        "holding": books.holding(holder),
        "free": books.free(holder),
        "reserve": books.reserve(holder),
        "to_pay": to_pay,
        "to_confirm": to_confirm,
        "history": FundEntry.objects.filter(holder=holder).order_by("-seq")[:30],
        "score": trust.score(holder),
        "cap": trust.cap_eur(holder),
        "committed": payers.committed(holder),
        "reserve_months": allocation.reserve_months(),
        "year": timezone.localdate().year,
    }


@login_required
def my_holding(request):
    if request.method == "POST" and request.POST.get("do") == "hand_over":
        holder = get_object_or_404(Holder, member=request.member)
        try:
            made = services.hand_over(holder)
            messages.success(
                request,
                _("Thank you. Now please send the euros on: you find below how much and to whom.") % {"n": len(made)}
                if made
                else _("You keep no euros for all of us any more. Thank you!"),
            )
        except FundError as e:
            messages.error(request, str(e))
        return redirect("tradefund:mine")
    return render(request, "tradefund/mine.html", _holder_page_context(request.member))


@login_required
def statement_page(request, year, fmt=""):
    from . import public

    holder = get_object_or_404(Holder, member=request.member)
    if fmt == "csv":
        response = HttpResponse(public.statement_csv(holder, year), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="unicorn-fund-statement-{year}.csv"'
        return response
    return render(request, "tradefund/statement.html", public.statement(holder, year))
