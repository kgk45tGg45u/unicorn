"""Every fund's balance on one page, for operators (P15.T12). It only reads.

It never reads the trust rating: only the trade fund itself may (HF-11), so holders' caps are not shown here.

The admin already shows each account's balance and each fund entry; this page adds them up. The totals are public
anyway (HF-7: open books).
"""

from decimal import Decimal

from django.db.models import Count, Sum

ZERO_UNIQ = Decimal("0.0000")
ZERO_EUR = Decimal("0.00")


def uniq_numbers() -> dict:
    from apps.ledger import services as ledger
    from apps.ledger.models import Account, AccountBalance, Hold

    def total(kind):
        return AccountBalance.objects.filter(account__kind=kind).aggregate(t=Sum("balance"))["t"] or ZERO_UNIQ

    funds_exist = Account.objects.filter(kind__in=(Account.FUND1, Account.FUND2)).count() == 2
    fund1 = ledger.balance(ledger.fund1()) if funds_exist else ZERO_UNIQ
    fund2 = ledger.balance(ledger.fund2()) if funds_exist else ZERO_UNIQ
    period = ledger.current_period()
    largest = (
        AccountBalance.objects.filter(account__kind=Account.MEMBER, balance__gt=0)
        .select_related("account__member")
        .order_by("-balance")[:30]
    )
    held = Hold.objects.filter(status=Hold.ACTIVE).aggregate(t=Sum("amount"), n=Count("id"))
    return {
        "fund1": fund1,
        "fund2": fund2,
        "outstanding": -fund2,
        "members": total(Account.MEMBER),
        "retirement": total(Account.RETIREMENT),
        "held": held["t"] or ZERO_UNIQ,
        "holds": held["n"],
        "accounts_with_uniq": AccountBalance.objects.filter(account__kind=Account.MEMBER, balance__gt=0).count(),
        "period": period,
        "largest": [{"member": row.account.member, "balance": row.balance} for row in largest],
    }


def trade_fund_numbers() -> dict:
    from apps.tradefund import books, public
    from apps.tradefund.models import Donation, FundEntry, Holder, PaymentRequest, PurchaseRequest

    holders = []
    reserve_total = ZERO_EUR
    for holder in Holder.objects.exclude(status=Holder.LEFT).select_related("member"):
        reserve = books.reserve(holder)
        reserve_total += reserve
        holders.append(
            {
                "holder": holder,
                "holding": books.holding(holder),
                "reserve": reserve,
                "free": books.free(holder),
            }
        )
    open_payments = PaymentRequest.objects.filter(status__in=PaymentRequest.OPEN)
    return {
        "total_eur": books.fund_total_eur(),
        "by_currency": public.totals_by_currency(),
        "reserve": reserve_total,
        "holders": holders,
        "open_payments": open_payments.count(),
        "open_payments_by_currency": list(
            open_payments.values("currency").annotate(t=Sum("amount"), n=Count("id")).order_by("currency")
        ),
        "purchases": list(PurchaseRequest.objects.values("status").annotate(n=Count("id")).order_by("status")),
        "donations": list(
            Donation.objects.filter(status="received")
            .values("currency")
            .annotate(t=Sum("amount"), n=Count("id"))
            .order_by("currency")
        ),
        "setasides": list(
            FundEntry.objects.filter(kind="setaside")
            .values("currency")
            .annotate(t=Sum("amount"), n=Count("id"))
            .order_by("currency")
        ),
    }
