from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from apps.core.fields import read_duration
from apps.core.words import day, plain
from apps.rules import words
from apps.rules.models import Parameter
from apps.rules.services import get_param

from . import calendar, engine, services, variants, vote
from . import group as group_module
from .forms import SuggestionForm
from .models import (
    CATEGORIES,
    ExpertAdviser,
    GroupDecision,
    GroupSeat,
    PlanningGroup,
    PlanPeriod,
    PlanProposal,
    PlanVariant,
)


def _percent(share) -> str:
    return plain((share * 100).quantize(engine.D("0.1")))


def _steps(period):
    """How a plan is made, with the days of this year and what happens now."""
    year = period.starts_on.year - 1

    def on(key):
        return calendar.on(key, year)

    rows = [
        ("proposals", _("Everybody can make suggestions"), on("proposals_open"), on("proposals_close")),
        (
            "drafting",
            _("Members chosen at random write two or three plans"),
            on("group_drawn"),
            on("drafting_close"),
        ),
        (
            "comments",
            _("Everybody can say what they think about the plans"),
            on("drafting_close") + timedelta(days=1),
            on("comments_close"),
        ),
        ("voting", _("All members vote"), on("vote_open"), on("vote_close")),
        ("adopted", _("The plan starts"), period.starts_on, None),
    ]
    now = [r[0] for r in rows].index(period.status) if period.status in {r[0] for r in rows} else 0
    if period.status == "proposals" and services.today() < on("proposals_open"):
        now = -1
    return [
        {"text": text, "first": a, "last": b, "done": i < now, "now": i == now}
        for i, (_key, text, a, b) in enumerate(rows)
    ]


def home(request):
    current = services.running_period()
    upcoming = PlanPeriod.objects.exclude(status__in=("running", "closed")).order_by("-starts_on").first()
    season = upcoming or services.next_period()
    variant = current.adopted_variant if current else None
    chosen = season.adopted_variant if season.status == "adopted" else None  # after the vote, before the first day
    kinds = dict(PlanProposal.KINDS)
    first = not PlanPeriod.objects.filter(status__in=("running", "closed")).exists()
    return render(
        request,
        "plan/home.html",
        {
            "running": current,
            "variant": variant,
            "tax": _percent(engine.implied_flat_tax(variant)) if variant else "",
            "upcoming": upcoming,
            "season": season,
            "steps": [] if first and season.status == "voting" else _steps(season),
            "proposals": [(kinds.get(k, k), rows) for k, rows in services.proposals_by_kind(season).items()],
            "window_open": services.proposals_open(),
            "days": services.suggestion_days(),
            "groups": PlanningGroup.objects.filter(period=season).select_related("period"),
            "chosen": chosen,
            "variants": [v for v in season.variants.filter(submitted=True) if v != chosen],
        },
    )


@login_required
def propose(request):
    p = request.POST
    form = SuggestionForm(p or None, initial={"kind": request.GET.get("kind", "")})
    if request.method == "POST":
        rule_change = p.get("kind") in ("parameter_change", "share_change")  # made on the page of the rule
        if rule_change or form.is_valid():
            if rule_change:
                title, brief = p.get("title", ""), p.get("brief", "")
                payload = {k: p[k] for k in ("key", "value") if p.get(k)}
            else:
                title, brief, payload = form.cleaned_data["title"], form.cleaned_data["brief"], form.payload()
            try:
                services.file_proposal(request.member, p["kind"], title, brief, payload)
                messages.success(request, _("Thank you. Your suggestion is in the list now."))
                return redirect("plan:home")
            except services.PlanError as e:
                messages.error(request, str(e))
    data = {
        "form": form,
        "window_open": services.proposals_open(),
        "days": services.suggestion_days(),
        "works": services.kinds_of_work(),
    }
    return render(request, "plan/propose.html", data)


def _group_action(request, group, seat):
    """What a member does on the page of the group. A problem comes as a PlanError with plain words."""
    p, member, do = request.POST, request.member, request.POST.get("do")
    if do in ("accept", "decline") and seat:
        group_module.answer(seat, do == "accept")
        if do == "accept":
            messages.success(request, _("Thank you for taking part!"))
        else:
            messages.success(request, _("Thank you for telling us. Somebody else will be chosen."))
    elif do == "volunteer":
        group_module.volunteer_adviser(member, group, p.get("statement", ""))
        messages.success(request, _("Thank you. The members who write the plans decide about it."))
    elif do == "hours":
        minutes = read_duration(p) or int(p.get("minutes") or 0)
        if not minutes:
            raise services.PlanError(_("Please say how long, in hours and minutes."))
        _entry, cut = group_module.record_hours(member, group, minutes, p.get("note", ""))
        if cut:
            messages.info(request, _("Only a part of it is paid, because you have reached the most hours for a week."))
        else:
            messages.success(request, _("Thank you. Your hours are in."))
    elif do == "vote":
        decision = get_object_or_404(GroupDecision, pk=p.get("decision"), group=group)
        group_module.vote(decision, member, p.get("answer") == "yes")
    elif do == "approve_adviser":
        group_module.propose_adviser(group, member, get_object_or_404(ExpertAdviser, pk=p.get("adviser"), group=group))
    elif do == "include":
        proposal = get_object_or_404(PlanProposal, pk=p.get("proposal"), period=group.period)
        variant = get_object_or_404(PlanVariant, pk=p.get("variant") or 0, period=group.period)
        payload = {"proposal": proposal.pk, "variant": variant.pk}
        names = {"what": proposal.ticket.title, "plan": variant.name}
        group_module.open_decision(group, member, "include", _("Take “%(what)s” into “%(plan)s”") % names, payload)
        messages.success(request, _("The others can vote on it now. You find it under “What we decide”."))
    elif do == "leave_out":
        proposal = get_object_or_404(PlanProposal, pk=p.get("proposal"), period=group.period)
        variants.leave_out(member, proposal, p.get("reason", ""))
    elif do == "new_variant":
        variants.create_variant(member, group.period, p.get("name", ""))


@login_required
def group_page(request, pk):
    group = get_object_or_404(PlanningGroup.objects.select_related("period", "ticket"), pk=pk)
    member = request.member
    seat = GroupSeat.objects.filter(group=group, member=member, replaced=False).first()
    if request.method == "POST":
        try:
            _group_action(request, group, seat)
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        except (services.PlanError, ValueError) as e:
            messages.error(request, str(e) if isinstance(e, services.PlanError) else _("Please enter numbers."))
        return redirect("plan:group", pk=pk)
    is_seat = seat is not None and seat.accepted is not False
    decisions = [(d, d.votes.get(member.number)) for d in group.decisions.all()]
    data = {
        "group": group,
        "seat": seat,
        "is_seat": is_seat,
        "seats": group_module.active_seats(group),
        "advisers": group.advisers.select_related("member"),
        "can_advise": not is_seat and group.advisers_until and services.today() <= group.advisers_until,
        "to_decide": [d for d in decisions if d[0].status == "open"],
        "decided": [d for d in decisions if d[0].status != "open"],
        "variants": group.period.variants.all(),
        "open_variants": [v for v in group.period.variants.all() if not v.submitted and not v.is_default],
        "proposals": group.period.proposals.select_related("ticket", "ticket__author"),
        "hours_done": group_module.week_minutes(member, services.today()) if is_seat else 0,
        "hours_most": plain(get_param("plan.group_hours_cap_per_week")),
        "plans_wanted": {"a": get_param("plan.variants_min"), "b": get_param("plan.variants_max")},
        "ready_by": calendar.on("drafting_close", group.period.starts_on.year - 1),
    }
    return render(request, "plan/group.html", data)


def _variant_action(request, variant):
    p, member, do = request.POST, request.member, request.POST.get("do")
    if do == "comment":
        vote.comment(variant, member, p.get("body", ""))
    elif do == "param":
        rule = Parameter.objects.filter(key=p.get("key", "")).first()
        typed = any(k in p for k in ("new_value", "percent", "day", "lines"))
        value = words.read(rule, p) if rule and typed else _guess(p.get("value", ""))
        variants.set_parameter(member, variant, p.get("key", ""), value)
    elif do == "budget":
        variants.set_budget_line(
            member, variant, p.get("category"), _number(p, "hours"), _number(p, "eur"), p.get("trade_code", "").strip()
        )
    elif do == "months":
        variants.set_every_month(member, variant, _number(p, "hours"), _number(p, "eur"))
    elif do == "summary":
        variants.set_summary(member, variant, p.get("summary", ""))
    elif do == "invest":
        variants.add_investment(member, variant, p.get("title", ""), _number(p, "eur"), _number(p, "hours"))
    elif do == "focus":
        variants.add_focus(member, variant, p.get("text", ""), trade_code=p.get("trade_code", "").strip())
    elif do == "closure":
        first = variant.period.starts_on
        variants.add_closure(
            member,
            variant,
            from_date=first + timedelta(days=31),
            hearing_until=first,
            trade_code=p.get("trade_code", "").strip(),
        )
    elif do == "take_out":
        variants.take_out(member, variant, p.get("list"), int(p.get("line") or 0))
    elif do == "submit":
        variants.submit_variant(member, variant)
        messages.success(request, _("This plan is finished. Everybody can read it now."))
    elif do == "copy":
        copy = variants.copy_variant(member, variant, p.get("name", ""))
        return redirect("plan:variant", pk=copy.pk)
    elif do == "check":
        if engine.check_variant(variant)["issues"]:
            messages.info(request, _("Some things do not fit yet. You see them at the top."))
        else:
            messages.success(request, _("Everything fits."))
    return None


def _number(data, name):
    return data.get(name, "").strip().replace(",", ".") or 0


def variant_page(request, pk):
    variant = get_object_or_404(PlanVariant.objects.select_related("period", "forecast"), pk=pk)
    member = getattr(request, "member", None)
    group = variant.period.groups.filter(kind="yearly").first()
    editor = bool(member and group and group_module.is_seat(member, group)) and not variant.submitted
    if request.method == "POST":
        if member is None:
            return redirect("account_login")
        try:
            answer = _variant_action(request, variant)
        except services.PlanError as e:
            messages.error(request, str(e))
        except (ValueError, ArithmeticError):
            messages.error(request, _("Please enter numbers."))
        else:
            if answer:
                return answer
        return redirect("plan:variant", pk=pk)
    lines = list(variant.budget_lines.all())
    chosen = Parameter.objects.filter(tier="plan", key=request.GET.get("rule", "")).first() if editor else None
    check = variant.engine_check or {}
    data = {
        "variant": variant,
        "group": group,
        "editor": editor,
        "check": check,
        "tax": vote.tax_of(variant) if check or variant.submitted else _percent(engine.implied_flat_tax(variant)),
        "differences": vote.differences(variant),
        "lines": [line for line in lines if line.hours or line.eur],
        "categories": CATEGORIES,
        "works": services.kinds_of_work() if editor else [],
        "rules": _rules_of_the_plan() if editor else [],
        "rule": chosen,
        "rule_value": variant.parameters.get(chosen.key, chosen.value) if chosen else None,
        "hours_a_month": _first(variant.planned_hours_per_month),
        "euros_a_month": _first(variant.expected_euros_in_per_month),
        "can_comment": member is not None and variant.period.status == "comments",
        "others": variant.period.variants.exclude(pk=variant.pk),
        "first_day": day(variant.period.starts_on),
    }
    return render(request, "plan/variant.html", data)


def _first(months) -> str:
    return plain(months[0]) if months else ""


def _rules_of_the_plan():
    """The rules that a plan can change, by name."""
    return sorted(((p.key, words.name(p)) for p in Parameter.objects.filter(tier="plan")), key=lambda r: r[1])


def compare_page(request, pk, other):
    a = get_object_or_404(PlanVariant, pk=pk)
    b = get_object_or_404(PlanVariant, pk=other, period_id=a.period_id)
    diff = variants.compare(a, b)
    counts = diff["counts"]
    rows = [
        (_("The tax"), f"{_percent(diff['implied_tax'][0])}%", f"{_percent(diff['implied_tax'][1])}%"),
        (_("Things that we buy or build"), *counts["investments"]),
        (_("Things that we do more of"), *counts["focus_items"]),
        (_("Things that we stop"), *counts["closures"]),
        *((words.name(k), words.show(k, x), words.show(k, y)) for k, x, y in diff["parameters"]),
    ]
    return render(request, "plan/compare.html", {"a": a, "b": b, "rows": rows, "same": not diff["parameters"]})


def _guess(text):
    """A typed value becomes a number or a truth value when it looks like one."""
    text = (text or "").strip()
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text
