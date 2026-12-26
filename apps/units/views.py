from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.decorators import sensitive_action
from apps.core.words import on_day, plain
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
            "can_check": is_worker and services.is_council_member(member, unit) and not services.works_alone(unit),
            "can_report": is_worker and can_decide,
            "has_decisions": is_worker and unit.decisions.exists(),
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
        messages.success(request, _("They have your message. You hear from us when they answer."))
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
        messages.success(request, _("You do not look for people any more."))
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
        messages.success(request, _("You do not work there any more."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:unit", slug=slug)


def rules_page(request, slug):
    from . import council_rules

    unit = get_object_or_404(Unit, slug=slug)
    rules = council_rules.current(unit)
    ctx = {"unit": unit, "rules": rules}
    if rules:
        ctx["quorum"] = plain(rules.quorum * 100)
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
        messages.success(request, _("Thank you. You have signed the rules."))
    except council_rules.RulesError as e:
        messages.error(request, str(e))
    return redirect("units:rules", slug=slug)


@login_required
def decision_list(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    can_open = services.can_decide_joins(request.member, unit)
    if request.method == "POST":
        if not can_open:
            messages.error(request, _("Only the people who decide for this workplace can ask the others."))
        else:
            decision = services.open_decision(
                request.member,
                unit,
                request.POST.get("title", "")[:120] or _("A question"),
                request.POST.get("text", ""),
                request.POST.get("kind", "other")
                if request.POST.get("kind") in ("production", "admission", "outside_prices", "other")
                else "other",
            )
            return redirect("units:decision", pk=decision.pk)
    decisions = list(unit.decisions.order_by("-opens_at"))
    return render(
        request,
        "units/decisions.html",
        {
            "unit": unit,
            "now_open": [d for d in decisions if d.status == "open"],
            "past": [d for d in decisions if d.status != "open"],
            "can_open": can_open,
        },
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
        messages.success(request, _("Thank you. Your answer counts."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:decision", pk=pk)


@login_required
@require_POST
def decline_turn(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    try:
        services.decline_turn(request.member, unit)
        messages.success(request, _("It is the turn of the next one of you now."))
    except services.UnitError as e:
        messages.error(request, str(e))
    return redirect("units:unit", slug=slug)


@login_required
def open_unit(request):
    """A workplace for several people. Somebody who works alone gets one in "Offer my work" (P15.T33)."""
    from django.urls import reverse

    from apps.catalogue import offering

    from .forms import OpenUnitForm

    if request.GET.get("item", "").isdigit():  # an old link of "I can make this"
        return redirect(f"{reverse('catalogue:offer_work')}?item={request.GET['item']}")
    mine = services.works_in(request.member)
    form = OpenUnitForm(request.POST or None, second=bool(mine))
    if request.method == "POST" and form.is_valid():
        try:
            unit = services.open_unit(request.member, form.cleaned_data)
        except services.UnitError as e:
            form.add_error(None, str(e))
        else:
            if unit.status == "paused":
                messages.info(request, _("Some members chosen at random look at your workplace first."))
            draft = offering.work_here(request.member, unit)  # they came from "Offer my work": back to it
            if draft is not None:
                messages.success(request, _("Your workplace is open. Now go on with your offer."))
                return redirect("catalogue:offer_step", step=offering.next_step(draft))
            return redirect("units:unit", slug=unit.slug)
    return render(request, "units/open.html", {"form": form, "mine": mine})


@login_required
def edit_unit(request, slug):
    """The unit's profile: name, description, when it makes things, place and the insurance answer (P15.T18, T36)."""
    from .forms import UnitProfileForm

    unit = get_object_or_404(Unit, slug=slug)
    if not services.can_edit_unit(request.member, unit):
        messages.error(request, _("Only the people who work here can change this page."))
        return redirect("units:unit", slug=slug)
    form = UnitProfileForm(request.POST if request.method == "POST" else None, instance=Unit.objects.get(pk=unit.pk))
    if request.method == "POST" and form.is_valid():
        try:
            services.update_profile(request.member, unit, form.cleaned_data)
        except services.UnitError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _("It is changed."))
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
    """ "Enter my hours": everything that waits for its hours, each with one question (P15.T34). Hours are typed in
    freely only for work that nobody buys: in social units and plan projects (owner, 2026-12-20)."""
    from . import to_enter
    from .forms import HandHoursForm
    from .models import HoursEntry, TimerSession

    member = request.member
    hand_units = services.hand_units(member)
    alone = any(services.works_alone(u) for u in hand_units)
    posted = request.POST if request.method == "POST" and hand_units else None
    form = HandHoursForm(posted, units=hand_units, alone=alone, initial={"date": services.today()})
    if request.method == "POST":
        if form.is_valid():
            data = form.cleaned_data
            try:
                entry = services.record_hours_by_hand(
                    member, data["unit"], data["date"], data["time"], note=data["note"], served=_served_member(request)
                )
            except services.UnitError as e:
                form.add_error(None, str(e))
            else:
                messages.success(request, _what_happens(entry))
                return redirect("units:my_hours")
        elif not hand_units:
            messages.error(request, _("Your hours come from what people order from you."))
            return redirect("units:my_hours")
    rows = to_enter.for_member(member)
    entries = HoursEntry.objects.filter(member=member).select_related("unit", "served_member", "check_ticket")
    return render(
        request,
        "units/hours.html",
        {
            "rows": [r for r in rows if not r.later],
            "later": [r for r in rows if r.later],
            "works": services.works_in(member, ending=True),
            "hand_units": hand_units,
            "alone": alone,
            "form": form,
            "drafts": list(entries.filter(status="draft")),
            "entries": list(entries.exclude(status="draft")[:100]),
            "to_confirm": HoursEntry.objects.filter(
                served_member=member, status="submitted", check_ticket__isnull=True
            ).select_related("unit", "member"),
            "timer": TimerSession.objects.filter(member=member).select_related("unit").first(),
        },
    )


def _what_happens(entry) -> str:
    """What happens with hours that were sent in: who looks at them."""
    if entry.status == "paid":
        return _("Thank you. Your hours are counted, and you have your UNIQ.")
    if entry.check_ticket_id:
        return _("Thank you. Two members chosen at random look at your hours, then you get your UNIQ.")
    if services.works_alone(entry.unit) and entry.served_member_id:
        who = {"who": entry.served_member.display_name}
        return _("Thank you. Now %(who)s is asked whether they are right. Then you get your UNIQ.") % who
    return _("Thank you. Your colleagues look at your hours, then you get your UNIQ.")


@login_required
@require_POST
def timer(request):
    try:
        if request.POST.get("action") == "start":
            unit = get_object_or_404(Unit, pk=request.POST.get("unit"))
            services.start_timer(request.member, unit)
        else:
            services.stop_timer(request.member)
            messages.success(request, _("The clock has stopped. Look at your time below, then send it."))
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
            raise services.UnitError(_("You have sent these hours already."))
        entry = services.submit_hand_draft(entry, served=_served_member(request))
        messages.success(request, _what_happens(entry))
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
        yes = request.POST.get("answer") == "yes"
        try:
            services.served_answer(entry, request.member, yes, request.POST.get("reason", ""))
        except services.UnitError as e:
            messages.error(request, str(e))
        else:
            said = _("Thank you. %(who)s gets the UNIQ for this work now.") % {"who": entry.member.display_name}
            messages.success(request, said if yes else _("Thank you. Two members chosen at random look at it now."))
        return redirect("core:home")  # where they were asked
    waiting = entry.status == "submitted" and not entry.check_ticket_id
    return render(request, "units/confirm_served.html", {"entry": entry, "waiting": waiting})


@login_required
def unit_hours(request, slug):
    unit = get_object_or_404(Unit, slug=slug)
    if not services.is_council_member(request.member, unit) and not services.is_worker(request.member, unit):
        messages.error(request, _("Only the people who work there can see its hours."))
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
        messages.error(request, _("Only the people who decide for this workplace can look at the hours."))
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
                messages.error(request, f"{entry.member.display_name}, {on_day(entry.date)}: {e}")
        if done:
            said = _("Thank you. They read what is wrong, and can write their hours down again.")
            messages.success(request, said if request.POST.get("answer") == "reject" else _("Thank you."))
        return redirect("units:approve", slug=slug)
    entries = list(services.waiting_for(request.member, unit))
    usual = [e for e in entries if not e.needs_extra_approval]  # the others need a reason each
    return render(request, "units/approve.html", {"unit": unit, "entries": entries, "usual": usual})


@login_required
def unit_report(request, slug):
    import csv
    from datetime import date, timedelta

    from django.http import HttpResponse
    from django.utils.dates import MONTHS

    unit = get_object_or_404(Unit, slug=slug)
    if not services.is_council_member(request.member, unit) and not services.can_decide_joins(request.member, unit):
        messages.error(request, _("Only the people who decide for this workplace can see this."))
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
    first = date(year, month, 1)
    before, after = first - timedelta(days=1), (first + timedelta(days=32)).replace(day=1)
    return render(
        request,
        "units/report.html",
        {
            "unit": unit,
            "year": year,
            "month": month,
            "r": report,
            "first": first,
            "before": before,
            "after": after if after <= today else None,
            "months": list(MONTHS.items()),
        },
    )


@login_required
def my_hours_totals(request):
    by_month, by_unit = services.my_hours_totals(request.member)
    return render(request, "units/my_totals.html", {"by_month": by_month, "by_unit": by_unit})
