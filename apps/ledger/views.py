import csv
from datetime import date
from decimal import InvalidOperation
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.core import money
from apps.core.decorators import sensitive_action
from apps.core.words import month, plain, uniq
from apps.rules.services import get_param
from apps.rules.words import amount

from . import services
from .models import Account, Entry

# What happened, in a word or two. The written reason beside it says exactly what it was for.
KIND_WORDS = {
    "hours_pay": gettext_lazy("For your work"),
    "tax": gettext_lazy("Your share for everyone"),
    "purchase": gettext_lazy("Bought"),
    "rent": gettext_lazy("Rent"),
    "transfer": gettext_lazy("Pension or support"),
    "retirement_in": gettext_lazy("To your savings"),
    "retirement_out": gettext_lazy("From your savings"),
    "cancel": gettext_lazy("End of the month"),
    "correction": gettext_lazy("Put right"),
}


def _rows(member):
    """The member's entries, newest first, each with the running balance after it."""
    account = services.member_account(member)
    entries = list(Entry.objects.filter(account=account).select_related("transaction").order_by("-transaction__seq"))
    tz = ZoneInfo(member.timezone)
    after = services.balance(account)
    rows = []
    for entry in entries:
        tx = entry.transaction
        rows.append(
            {
                "when": tx.created_at.astimezone(tz),
                "kind": KIND_WORDS.get(tx.kind, tx.kind),
                "reason": tx.reason,
                "amount": entry.amount,
                "size": abs(entry.amount),
                "balance": after,
            }
        )
        after -= entry.amount
    return rows


def _member_or_none(request):
    member = request.member
    if member is None or not Account.objects.filter(kind=Account.MEMBER, member=member).exists():
        return None
    return member


@login_required
def my_uniq(request):
    member = _member_or_none(request)
    if member is None:
        return render(request, "ledger/no_account.html")
    account = services.member_account(member)
    page = Paginator(_rows(member), 50).get_page(request.GET.get("page"))
    return render(
        request,
        "ledger/my_account.html",
        {
            "balance": services.balance(account),
            "held": services.balance(account) - services.available(account),
            "available": services.available(account),
            "retirement": services.balance(services.retirement_account(member)),
            "tax": amount("%", services.current_period().tax_rate),
            "page": page,
        },
    )


@login_required
def my_uniq_csv(request):
    member = _member_or_none(request)
    if member is None:
        return redirect("ledger:my_uniq")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="my-uniq.csv"'
    writer = csv.writer(response)
    writer.writerow([_("date"), _("kind"), _("reason"), _("amount"), _("balance")])
    for row in _rows(member):
        writer.writerow([row["when"].isoformat(), str(row["kind"]), row["reason"], row["amount"], row["balance"]])
    return response


# --- The open books: public, no personal data, no member numbers ---


def _period_totals(period):
    from django.db.models import Sum

    def total(kind, account_kind):
        value = Entry.objects.filter(
            transaction__period=period, transaction__kind=kind, account__kind=account_kind, amount__gt=0
        ).aggregate(t=Sum("amount"))["t"]
        return value or 0

    return {
        "period": f"{period.year}-{period.month:02d}",
        "issued": total("hours_pay", "member"),
        "tax": total("tax", "fund2"),
        "spent": total("purchase", "fund1") + total("rent", "fund1"),
        "tax_rate": period.tax_rate,
        "status": period.status,
        "month": _month_name(period),
        "tax_percent": amount("%", period.tax_rate),
    }


def _month_name(period) -> str:
    return month(date(period.year, period.month, 1))


def _in_words(snapshot):
    """One closed month with its shares in percent, for the exact table."""
    return {
        "s": snapshot,
        "month": _month_name(snapshot.period),
        "tax": amount("%", snapshot.tax_rate_used),
        "next_tax": amount("%", snapshot.tax_rate_next) if snapshot.tax_rate_next is not None else "–",
    }


def open_books(request):
    from apps.core import restore
    from apps.macro import tax
    from apps.macro.models import MacroSnapshot

    from .models import AuditRun, DailyFingerprint, Period

    current = services.current_period()
    return render(
        request,
        "ledger/open_books.html",
        {
            "outstanding": -services.balance(services.fund2()),
            "fund1": services.balance(services.fund1()),
            "current": _period_totals(current),
            "closed": [_period_totals(p) for p in Period.objects.filter(status=Period.CLOSED)[:24]],
            "fingerprints": DailyFingerprint.objects.all()[:30],
            "audit": AuditRun.objects.first(),
            "restore": restore.last_ok(),
            "snapshots": [_in_words(s) for s in MacroSnapshot.objects.select_related("period")[:24]],
            "tax_explanation": tax.EXPLANATION,
            "tax_formula": tax.FORMULA,
        },
    )


def open_books_csv(request):
    from .models import Period

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="unicorn-period-totals.csv"'
    writer = csv.writer(response)
    writer.writerow(["period", "status", "tax_rate", "issued", "tax", "spent"])
    for period in Period.objects.order_by("year", "month"):
        t = _period_totals(period)
        writer.writerow([t["period"], t["status"], t["tax_rate"], t["issued"], t["tax"], t["spent"]])
    return response


def _amount_typed(text):
    """What somebody typed as a number of UNIQ, or None: "5", "2.5" and "2,5" are all right."""
    try:
        return money.typed(text)
    except InvalidOperation:
        return None


@login_required
@sensitive_action(allow_get=True)
def retirement(request):
    member = _member_or_none(request)
    if member is None:
        return render(request, "ledger/no_account.html")
    error = None
    typed = request.POST.get("amount", "") if request.method == "POST" else request.GET.get("amount", "")
    if request.method == "POST":
        number, back = _amount_typed(typed), request.POST.get("direction") == "out"
        try:
            if number is None:
                raise services.LedgerError(_("Please write how many UNIQ, as a number. For example: 5"))
            (services.from_retirement if back else services.to_retirement)(member, number)
        except services.LedgerError as e:
            error = str(e)
        else:
            words = {"n": uniq(number)}
            messages.success(
                request,
                _("%(n)s UNIQ are back in your account.") % words
                if back
                else _("You have saved %(n)s UNIQ for later.") % words,
            )
            return redirect("ledger:retirement")
    elif _amount_typed(typed) is not None:
        typed = plain(_amount_typed(typed))  # a message may suggest an amount
    account = services.member_account(member)
    return render(
        request,
        "ledger/retirement.html",
        {
            "error": error,
            "typed": typed,
            "available": services.available(account),
            "retirement": services.balance(services.retirement_account(member)),
            "may_take_back": services.may_take_back(member),
            "age": get_param("economy.pension.age"),
        },
    )


def fingerprints_json(request):
    """The published daily fingerprints as data, for anyone to compare with a restored database (HF-7)."""
    from django.http import JsonResponse

    from .models import DailyFingerprint

    rows = DailyFingerprint.objects.order_by("-date")[:800]
    return JsonResponse(
        [{"date": str(r.date), "chain": r.chain, "seq": r.seq, "hash": r.hash} for r in rows], safe=False
    )
