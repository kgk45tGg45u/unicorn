import csv
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from apps.core import money
from apps.core.decorators import sensitive_action
from apps.core.words import plain
from apps.ledger.services import current_period
from apps.members.assist import assist_never
from apps.rules.models import Parameter
from apps.rules.services import get_param

from . import tax, world
from .models import MacroSnapshot


def on_track(request):
    """ "Are we on track?": the real world against the simulation's default world (docs/03 section 10)."""
    snap = MacroSnapshot.objects.first()
    real = snap.world if snap else world.world_metrics(current_period())
    rows, benchmark, _year = world.on_track(real, world.months_since_launch())
    return render(
        request,
        "macro/on_track.html",
        {"rows": rows, "month_index": world.months_since_launch(), "has_snapshot": snap is not None},
    )


def snapshots_csv(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="unicorn-macro-snapshots.csv"'
    writer = csv.writer(response)
    fields = [
        "hours_paid", "tax", "net_issued", "transfers", "spent", "cancelled", "outstanding", "months_of_spending",
        "consumption", "social", "accumulation", "trade", "waste", "depreciation", "inventory_change",
        "hours_residual", "tax_rate_used", "tax_rate_next",
    ]  # fmt: skip
    writer.writerow(["period", *fields])
    for s in MacroSnapshot.objects.order_by("period__year", "period__month"):
        writer.writerow([str(s.period), *[getattr(s, f) for f in fields]])
    return response


def forecast_data_csv(request):
    """The numbers experts feed into ../Unicorn-simulation. No personal data and no member numbers."""
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="unicorn-forecast-data.csv"'
    writer = csv.writer(response)
    writer.writerow(["section", "key", "value"])
    for s in MacroSnapshot.objects.order_by("period__year", "period__month"):
        month = str(s.period)
        writer.writerow(["month", f"{month}.tax_rate_used", s.tax_rate_used])
        for key, value in (s.world or {}).items():
            writer.writerow(["world", f"{month}.{key}", value if value is not None else ""])
        for key, light in (s.lights or {}).items():
            writer.writerow(["light", f"{month}.{key}", f"{light.get('color')}:{light.get('value') or ''}"])
    for p in Parameter.objects.order_by("key"):
        writer.writerow(["parameter", p.key, p.value])
    return response


def tax_explanation():
    return tax.EXPLANATION or _("")


@assist_never
@login_required
def my_world(request):
    """Optional: "I have a capitalist job" and "my net hourly wage", for the world tracker and attractiveness."""
    from apps.members import services as member_services

    member = request.member
    if request.method == "POST":
        choice = request.POST.get("has_job", "")
        member.has_capitalist_job = {"yes": True, "no": False}.get(choice)
        member.save(update_fields=["has_capitalist_job"])
        typed = request.POST.get("wage", "").strip()
        try:
            wage = money.typed(typed) if typed else None
            if wage is not None and not 0 <= wage < 10000:
                raise InvalidOperation
        except InvalidOperation:
            problem = _("Please write only a number, for example 17.50")
            return render(request, "macro/my_world.html", {"member": member, "wage": typed, "problem": problem})
        member_services.set_private(member, net_hourly_wage_eur="" if wage is None else str(wage))
        messages.success(request, _("Thank you. It is saved."))
        return redirect("macro:my_world")
    private = member_services.get_private(member)
    return render(
        request,
        "macro/my_world.html",
        {"member": member, "wage": private.get("net_hourly_wage_eur", "")},
    )


@login_required
@sensitive_action(allow_get=True)
def retirement_payout(request):
    """After pension age: start or stop a payout plan from the retirement account (docs/03 section 5)."""
    from apps.ledger import services as ledger
    from apps.ledger.models import Account
    from apps.members import services as member_services

    from . import retirement
    from .models import RetirementPlan

    member = request.member
    if not Account.objects.filter(kind=Account.RETIREMENT, member=member).exists():
        return render(request, "ledger/no_account.html")  # it opens when they become a member
    if request.method == "POST":
        try:
            if request.POST.get("do") == "stop":
                retirement.stop_plan(member)
                messages.success(request, _("It has stopped. What is left stays in your savings."))
            else:
                retirement.start_plan(member)
                messages.success(request, _("From now on you get a part of your savings every month."))
        except ledger.LedgerError as e:
            messages.error(request, str(e))
        return redirect("macro:retirement_payout")
    plan = RetirementPlan.objects.filter(member=member).first()
    monthly, months = retirement.monthly_amount(member, plan)
    return render(
        request,
        "macro/retirement_payout.html",
        {
            "plan": plan,
            "at_age": member_services.has_reached_pension_age(member),
            "age": get_param("economy.pension.age"),
            "balance": ledger.balance(ledger.retirement_account(member)),
            "monthly": monthly,
            "years": plain(round(Decimal(months) / 12, 1)),
        },
    )
