from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.decorators import sensitive_action
from apps.members.assist import assist_allowed

from . import finding, services
from .models import JoinRequest, Unit


def unit_list(request):
    """All units; a member's own units come first, each with its Work page and what it has in the market."""
    units = Unit.objects.exclude(status__in=["closed", "merged"]).exclude(kind="coordination")
    member = request.member if request.user.is_authenticated else None
    mine = services.my_units_overview(member) if member else []
    postings = finding.postings_for(member)[:12]
    return render(request, "units/list.html", {"units": units, "mine": mine, "postings": postings})


def unit_page(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    member = request.member if request.user.is_authenticated else None
    is_worker = bool(member) and services.is_worker(member, unit)
    can_decide = bool(member) and services.can_decide_joins(member, unit)
    monthly, worker_count = services.public_numbers(unit)
    offers = unit.offers.select_related("item", "item__uom").exclude(status="retired").order_by("item__name")
    if not is_worker:
        offers = offers.filter(status="active")  # drafts are the unit's own business
    offers = list(offers)
    return render(
        request,
        "units/unit.html",
        {
            "unit": unit,
            "place": "work" if is_worker else "market",  # where the back link leads
            "workers": [m.member for m in services.workers(unit)],
            "is_worker": is_worker,
            "monthly": monthly,
            "worker_count": worker_count,
            "responsible": services.responsible(unit),
            "i_am_responsible": bool(member)
            and (services.responsible(unit) or None) is not None
            and services.responsible(unit).member_id == member.pk,
            "can_join": bool(member) and not is_worker,
            "can_edit": bool(member) and services.can_edit_unit(member, unit),
            "offers": offers,
            "in_market": any(o.status == "active" for o in offers),
            "requests": unit.join_requests.filter(status="open").select_related("member", "posting")
            if can_decide
            else [],
            "postings": unit.people_wanted.filter(status="open") if unit.status in finding.TAKING_PEOPLE else [],
            "asked": bool(member) and unit.join_requests.filter(member=member, status="open").exists(),
        },
    )


@login_required
@require_POST
def request_join(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    posting = request.POST.get("posting", "")
    posting = unit.people_wanted.filter(pk=posting).first() if posting.isdigit() else None
    try:
        services.request_to_join(unit, request.member, request.POST.get("message", "")[:500], posting=posting)
        messages.success(request, _("Your request was sent. You get a message when they answer."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:unit", slug=slug)


@login_required
def look_for_people(request, slug):
    """ "We are looking for people": what for, how many, and the searches that are running (P15.T30)."""
    from .forms import PeopleWantedForm

    unit = get_object_or_404(Unit, slug=slug)
    if not services.can_edit_unit(request.member, unit):
        messages.error(request, _("Only the people who work here can look for others."))
        return redirect("units:unit", slug=slug)
    form = PeopleWantedForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            finding.post(request.member, unit, **form.cleaned_data)
        except services.UnitError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _("People can see now that you are looking for them."))
            return redirect("units:people", slug=slug)
    postings = unit.people_wanted.filter(status="open")
    return render(request, "units/people.html", {"unit": unit, "form": form, "postings": postings})


@login_required
@require_POST
def stop_looking(request, pk):
    from .models import PeopleWanted

    posting = get_object_or_404(PeopleWanted.objects.select_related("unit"), pk=pk)
    try:
        finding.stop(request.member, posting)
        messages.success(request, _("The search has ended."))
    except services.UnitError as e:
        messages.error(request, str(e))
        return redirect("units:unit", slug=posting.unit.slug)
    return redirect("units:people", slug=posting.unit.slug)


@sensitive_action
@require_POST
def decide_join(request, pk):
    join_request = get_object_or_404(JoinRequest, pk=pk)
    try:
        services.decide_join(join_request, request.member, request.POST.get("answer") == "accept")
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:unit", slug=join_request.unit.slug)


@login_required
@require_POST
def leave(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    try:
        services.leave_unit(request.member, unit)
        messages.success(request, _("You left the unit."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:unit", slug=slug)


def rules_page(request, slug):
    from . import council_rules

    unit = get_object_or_404(Unit, slug=slug)
    rules = council_rules.current(unit)
    ctx = {"unit": unit, "rules": rules}
    if rules:
        ctx["signed"], ctx["unsigned"] = council_rules.signers(unit)
        member = request.member if request.user.is_authenticated else None
        ctx["can_sign"] = bool(member) and member in ctx["unsigned"]
    return render(request, "units/rules.html", ctx)


@sensitive_action
@require_POST
def sign_rules(request, slug):
    from . import council_rules

    unit = get_object_or_404(Unit, slug=slug)
    try:
        council_rules.sign_current(request.member, unit)
        messages.success(request, _("You signed the rules."))
    except council_rules.RulesError as e:
        messages.error(request, str(e))
    return redirect("units:rules", slug=slug)


@login_required
def decision_list(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    can_open = services.can_decide_joins(request.member, unit)
    if request.method == "POST":
        if not can_open:
            messages.error(request, _("Only the unit's council can open a decision."))
        else:
            decision = services.open_decision(
                request.member,
                unit,
                request.POST.get("title", "")[:120] or _("Untitled"),
                request.POST.get("text", ""),
                request.POST.get("kind", "other")
                if request.POST.get("kind") in ("production", "admission", "outside_prices", "other")
                else "other",
            )
            return redirect("units:decision", pk=decision.pk)
    return render(
        request,
        "units/decisions.html",
        {"unit": unit, "decisions": unit.decisions.order_by("-opens_at"), "can_open": can_open},
    )


@login_required
def decision_page(request, pk):
    from .models import CouncilDecision

    decision = get_object_or_404(CouncilDecision, pk=pk)
    voted = decision.votes.filter(member=request.member).first()
    can_vote = decision.status == "open" and services.is_council_member(request.member, decision.unit) and voted is None
    return render(request, "units/decision.html", {"d": decision, "voted": voted, "can_vote": can_vote})


@sensitive_action
@require_POST
def decision_vote(request, pk):
    from .models import CouncilDecision

    decision = get_object_or_404(CouncilDecision, pk=pk)
    try:
        services.vote(decision, request.member, request.POST.get("vote", ""))
        messages.success(request, _("Your vote was recorded."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:decision", pk=pk)


@login_required
@require_POST
def decline_turn(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    try:
        services.decline_turn(request.member, unit)
        messages.success(request, _("You declined. The next worker has the responsibility."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:unit", slug=slug)


@login_required
def open_unit(request):
    from django.urls import reverse

    from apps.catalogue.models import Item

    from .forms import OpenUnitForm

    initial = {"item": request.GET.get("item")} if (request.GET.get("item") or "").isdigit() else {}
    mine = services.works_in(request.member)
    form = OpenUnitForm(request.POST or None, initial=initial, second=bool(mine))
    if request.method == "POST" and form.is_valid():
        try:
            unit = services.open_unit(request.member, form.cleaned_data)
        except services.UnitError as e:
            form.add_error(None, str(e))
        else:
            if unit.status == "paused":
                messages.info(request, _("Your unit is waiting for random confirmers to look at it."))
            item = Item.objects.filter(pk=form.cleaned_data.get("item") or 0).exclude(status="retired").first()
            if item is not None:  # "I can make this": go on to the offer of that item (P15.T20)
                return redirect(reverse("catalogue:offer_new", args=[unit.slug]) + f"?item={item.pk}")
            return redirect("units:unit", slug=unit.slug)
    item = Item.objects.filter(pk=initial.get("item") or 0).first()
    suggestions = finding.suggest(request.member, item.name, item.kind, item=item) if item is not None else []
    return render(request, "units/open.html", {"form": form, "item": item, "mine": mine, "suggestions": suggestions})


@login_required
def edit_unit(request, slug):
    """The unit's profile: name, description, place and the insurance answer (P15.T18)."""
    from .forms import UnitProfileForm

    unit = get_object_or_404(Unit, slug=slug)
    if not services.can_edit_unit(request.member, unit):
        messages.error(request, _("Only the unit's responsible or its council can change the unit's profile."))
        return redirect("units:unit", slug=slug)
    form = UnitProfileForm(request.POST or None, instance=Unit.objects.get(pk=unit.pk))
    if request.method == "POST" and form.is_valid():
        try:
            services.update_profile(request.member, unit, form.cleaned_data)
        except services.UnitError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _("The unit's profile was saved."))
            return redirect("units:unit", slug=slug)
    return render(request, "units/edit.html", {"unit": unit, "form": form})


@login_required
@require_POST
def reopen(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    try:
        services.reopen_unit(request.member, unit)
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:unit", slug=slug)


def _served_member(request):
    """The member served, from the number typed in (optional)."""
    from apps.members.models import Member

    number = (request.POST.get("served") or "").strip().upper()
    if not number:
        return None
    found = Member.objects.filter(number=number, deleted=False).first()
    if found is None:
        raise services.UnitError(_("There is no member with the number %(number)s.") % {"number": number})
    return found


@assist_allowed("hours_entry")
@login_required
def my_hours(request):
    """My hours. Hours are typed in by hand only in social units and plan projects (owner, 2026-12-20)."""
    from datetime import date as date_cls

    from .models import HoursEntry, TimerSession

    member = request.member
    my_units = [m.unit for m in member.unit_memberships.filter(left_at__isnull=True).select_related("unit")]
    hand_units = services.hand_units(member)
    if request.method == "POST":
        try:
            unit = next(u for u in hand_units if str(u.pk) == request.POST.get("unit"))
            minutes = int(request.POST.get("hours") or 0) * 60 + int(request.POST.get("minutes") or 0)
            day = date_cls.fromisoformat(request.POST.get("date", ""))
            entry = services.record_hours_by_hand(
                member, unit, day, minutes, note=request.POST.get("note", ""), served=_served_member(request)
            )
            if entry.status == "paid":
                messages.success(request, _("Your hours were approved and paid."))
            elif entry.served_member_id and not entry.check_ticket_id:
                messages.success(request, _("Your hours were sent. The member you served is asked to confirm them."))
            elif entry.check_ticket_id:
                messages.success(request, _("Your hours were sent. Two random members will check them."))
            else:
                messages.success(request, _("Your hours were sent for approval."))
        except (StopIteration, ValueError) as e:
            messages.error(
                request,
                str(e) if isinstance(e, services.UnitError) else _("Please check the unit, the date and the time."),
            )
        return redirect("units:my_hours")
    entries = list(HoursEntry.objects.filter(member=member).select_related("unit", "check_ticket")[:100])
    to_confirm = HoursEntry.objects.filter(
        served_member=member, status="submitted", check_ticket__isnull=True
    ).select_related("unit", "member")
    return render(
        request,
        "units/hours.html",
        {
            "units": my_units,
            "hand_units": hand_units,
            "other_units": [u for u in my_units if u not in hand_units and u.kind != "coordination"],
            "entries": entries,
            "to_confirm": to_confirm,
            "timer": TimerSession.objects.filter(member=member).select_related("unit").first(),
            "today": services.timezone.now().astimezone(services.BERLIN).date().isoformat(),
        },
    )


@login_required
@require_POST
def timer(request):
    try:
        if request.POST.get("action") == "start":
            unit = get_object_or_404(Unit, pk=request.POST.get("unit"))
            services.start_timer(request.member, unit)
        else:
            services.stop_timer(request.member)
            messages.success(request, _("Your time was saved as a draft. Send it for approval below."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:my_hours")


@assist_allowed("hours_entry")
@login_required
@require_POST
def submit_draft(request, pk):
    from .models import HoursEntry

    entry = get_object_or_404(HoursEntry, pk=pk, member=request.member)
    try:
        if entry.status != "draft":
            raise services.UnitError(_("These hours were already sent."))
        services.submit_hand_draft(entry, served=_served_member(request))
        messages.success(request, _("Your hours were sent."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:my_hours")


@sensitive_action
def confirm_served(request, pk):
    """The member served confirms hours typed in by a person working alone, or says they are wrong."""
    from .models import HoursEntry

    entry = get_object_or_404(HoursEntry.objects.select_related("unit", "member"), pk=pk)
    if entry.served_member_id != request.member.pk:
        raise Http404
    if request.method == "POST":
        try:
            services.served_answer(
                entry, request.member, request.POST.get("answer") == "yes", request.POST.get("reason", "")
            )
        except services.UnitError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, _("Thank you."))
        return redirect("units:my_hours")
    waiting = entry.status == "submitted" and not entry.check_ticket_id
    return render(request, "units/confirm_served.html", {"entry": entry, "waiting": waiting})


@login_required
def unit_hours(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    if not services.is_council_member(request.member, unit) and not services.is_worker(request.member, unit):
        messages.error(request, _("Only workers of the unit can see its hours."))
        return redirect("units:unit", slug=slug)
    return render(
        request,
        "units/unit_hours.html",
        {"unit": unit, "entries": unit.hours.exclude(status="draft").select_related("member")[:200]},
    )


@sensitive_action
def approve_page(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    if not services.is_council_member(request.member, unit):
        messages.error(request, _("Only council members can approve hours."))
        return redirect("units:unit", slug=slug)
    if request.method == "POST":
        from .models import HoursEntry

        done = 0
        reason = request.POST.get("reason", "")
        for entry in HoursEntry.objects.filter(
            unit=unit, pk__in=[int(x) for x in request.POST.getlist("entry") if x.isdigit()]
        ):
            try:
                if request.POST.get("answer") == "reject":
                    services.reject_hours(entry, request.member, reason)
                else:
                    services.approve_hours(entry, request.member, reason)
                done += 1
            except services.UnitError as e:
                messages.error(request, f"{entry.member.display_name}, {entry.date}: {e}")
        if done:
            messages.success(request, _("Done."))
        return redirect("units:approve", slug=slug)
    return render(request, "units/approve.html", {"unit": unit, "entries": services.waiting_for(request.member, unit)})


@login_required
def unit_report(request, slug):
    import csv
    from datetime import date

    from django.http import HttpResponse

    unit = get_object_or_404(Unit, slug=slug)
    if not services.is_council_member(request.member, unit) and not services.can_decide_joins(request.member, unit):
        messages.error(request, _("Only council members can see the report."))
        return redirect("units:unit", slug=slug)
    today = date.today()
    try:
        year, month = int(request.GET.get("year", today.year)), int(request.GET.get("month", today.month))
        report = services.unit_report(unit, year, month)
    except ValueError:
        year, month = today.year, today.month
        report = services.unit_report(unit, year, month)
    if request.GET.get("format") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{unit.slug}-{year}-{month:02d}.csv"'
        writer = csv.writer(response)
        writer.writerow(["kind", "name", "minutes"])
        for kind in ("by_worker", "by_activity", "by_status"):
            for name, minutes in report[kind]:
                writer.writerow([kind[3:], name, minutes])
        return response
    return render(request, "units/report.html", {"unit": unit, "year": year, "month": month, "r": report})


@login_required
def my_hours_totals(request):
    by_month, by_unit = services.my_hours_totals(request.member)
    return render(request, "units/my_totals.html", {"by_month": by_month, "by_unit": by_unit})
