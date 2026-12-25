import io

from django.contrib import messages
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from apps.core.markdown import render as markdown

from . import contract_words, crypto, services
from .assist import assist_never
from .forms import OthersSeeForm, PrivateForm
from .models import (
    Availability,
    ContractTemplate,
    LaunchClick,
    Licence,
    Member,
    PrivateFile,
    Signature,
    SiteState,
    Skill,
)


@login_required
def my_account(request):
    member = request.member
    if member is None:
        return redirect("members:join_about")
    missing = []
    if member.status == Member.APPLICANT:
        if member.joined_at is None:
            missing.append("contract")
        missing.append("verification")
    return render(
        request,
        "members/my_account.html",
        {
            "member": member,
            "missing": missing,
            "vouches": member.vouches_received.select_related("voucher"),
            "checks": member.checks_received.select_related("helper"),
            "offer_contact": services.get_private(member).get("offer_contact", ""),
            **_reputation_context(member),
        },
    )


def _reputation_context(member):
    from apps.reputation import services as reputation

    return {"helpful_count": reputation.helpful_count(member), "my_topics": reputation.my_topics(member)}


def public_profile(request, number):
    member = get_object_or_404(Member, number=number, deleted=False)
    badges = []
    if member.public_profile:
        badges = [
            {"kind": label, "key": key} for key, label in Licence.KINDS if services.has_verified_licence(member, key)
        ]
    from apps.tickets.flags import is_hidden

    hidden = is_hidden("profile", member.pk) and getattr(request, "member", None) != member
    return render(
        request,
        "members/public_profile.html",
        {
            "profile": member,
            "skills": member.skills.all() if member.public_profile else [],
            "badges": badges,
            "hidden": hidden,
        },
    )


def _parts(template):
    """Split the contract body into (title, text) parts at its '## ' headings."""
    parts = []
    for chunk in template.body_md.split("## ")[1:]:
        title, _sep, text = chunk.partition("\n")
        parts.append({"title": title.strip(), "text": markdown(text.strip())})
    return parts


def contract(request):
    """The current membership contract. Anyone can read it; signing needs an account."""
    member = request.member if request.user.is_authenticated else None
    if request.user.is_authenticated and member is None:
        return redirect("core:home")
    readonly = member is None
    template = ContractTemplate.objects.filter(kind="membership", is_current=True).first()
    if template is None:
        raise Http404
    parts = _parts(template)
    for i, line in enumerate(contract_words.simple_lines(template)[: len(parts)]):
        parts[i]["simple"] = line
    already = bool(member) and Signature.objects.filter(member=member, template=template).exists()
    error = False
    if request.method == "POST" and readonly:
        return redirect("account_login")
    if request.method == "POST" and not already:
        if all(request.POST.get(f"accept_{i}") for i in range(len(parts))):
            services.sign(member, template, "click")
            messages.success(request, _("Thank you. You have signed the contract."))
            return redirect("members:join_next")
        error = True
        for i, part in enumerate(parts):  # keep the ticks, and show where one is missing
            part["ticked"] = bool(request.POST.get(f"accept_{i}"))
    return render(
        request,
        "members/contract.html",
        {
            "template": template,
            "parts": parts,
            "already": already,
            "error": error,
            "readonly": readonly,
            "joining": member is not None and member.joined_at is None,
        },
    )


@assist_never
@login_required
def private_file(request, pk):
    pf = get_object_or_404(PrivateFile, pk=pk)
    if not services.can_view_file(request.member, pf):
        return HttpResponseForbidden(_("You are not allowed to open this file."))
    try:
        name, data = services.read_private_file(pf)
    except crypto.KeyDestroyed:
        raise Http404 from None
    return FileResponse(io.BytesIO(data), as_attachment=True, filename=name, content_type=pf.content_type)


@login_required
def vouch_page(request):
    member = request.member
    if member is None or not services.is_verified(member):
        return HttpResponseForbidden(_("Only verified members can vouch for others."))
    error = None
    if request.method == "POST":
        target = Member.objects.filter(number=request.POST.get("number", "").strip().upper(), deleted=False).first()
        if target is None:
            error = _("We could not find a member with that number.")
        else:
            try:
                services.vouch(member, target, request.POST.get("statement", ""))
            except services.IdentityError as e:
                error = str(e)
            else:
                messages.success(request, _("Thank you. Your vouch is recorded."))
                return redirect("members:vouch")
    return render(request, "members/vouch.html", {"error": error})


@login_required
def identity_check_page(request):
    member = request.member
    if member is None or not (services.is_verified(member) and member.is_identity_helper):
        return HttpResponseForbidden(_("Only identity helpers can record in-person checks."))
    error = None
    if request.method == "POST":
        target = Member.objects.filter(number=request.POST.get("number", "").strip().upper(), deleted=False).first()
        seen_on = parse_date(request.POST.get("seen_on", ""))
        if target is None:
            error = _("We could not find a member with that number.")
        elif seen_on is None:
            error = _("Please enter the date as YYYY-MM-DD.")
        else:
            try:
                services.record_in_person_check(member, target, seen_on, request.POST.get("town", ""))
            except services.IdentityError as e:
                error = str(e)
            else:
                messages.success(request, _("The check is recorded."))
                return redirect("members:identity_check")
    return render(request, "members/identity_check.html", {"error": error})


NOTICE_FOREIGN = gettext_lazy(
    "The laws of your country apply to your work, your sales and the money you hold: "
    "taxes, VAT, labour law and licences. Unicorn starts as a German association, and members abroad are welcome."
)
NOTICE_BENEFITS = gettext_lazy(
    "Income from Unicorn can count against means-tested benefits. We will warn you again when you pass 15 hours a week."
)


JOINING = "joining"  # where the session keeps the first answers until the person is an applicant


@login_required
def join_about(request):
    """Joining, step 3: how others see you. Steps 1 and 2, the email and its code, belong to the login library."""
    if request.member is not None:
        return redirect("members:join_next")
    state_trial = services.in_trial_year()
    if state_trial:
        ends = services.trial_ends_at()
        if request.method == "POST" and request.POST.get("waitlist"):
            services.add_to_waitlist(request.user.email)
            messages.success(request, _("You are on the waiting list. We will email you when Unicorn opens."))
            return redirect("core:home")
        return render(request, "members/join_trial.html", {"ends": ends})
    form = OthersSeeForm(request.POST or None, initial=request.session.get(JOINING))
    if request.method == "POST" and form.is_valid():
        request.session[JOINING] = form.cleaned_data  # until the next step; the private answers never go in there
        return redirect("members:join_private")
    return render(request, "members/join_about.html", {"form": form})


@login_required
def join_private(request):
    """Joining, step 4: the name in the ID, the birthday, the phone. With it the applicant is made."""
    if request.member is not None:
        return redirect("members:join_next")
    others_see = request.session.get(JOINING)
    if not others_see or services.in_trial_year():
        return redirect("members:join_about")
    form = PrivateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.create_member_from_about(request.user, {**others_see, **form.cleaned_data})
        except services.TooYoung as e:
            form.add_error("birth_date", str(e))
        else:
            del request.session[JOINING]
            return redirect("members:contract")
    return render(request, "members/join_private.html", {"form": form, "name": others_see["display_name"]})


@login_required
def join_next(request):
    member = request.member
    if member is None:
        return redirect("members:join_about")
    notices = []
    if member.country != "DE":
        notices.append(NOTICE_FOREIGN)
    if member.receives_benefits:
        notices.append(NOTICE_BENEFITS)
    context = {"member": member, "notices": notices, "steps": services.joining_steps(member)}
    return render(request, "members/join_next.html", context)
    return render(request, "members/join_next.html", {"member": member, "notices": notices})


@login_required
def launch(request):
    member = request.member
    state = SiteState.get()
    if member is None or not member.is_founder:
        return HttpResponseForbidden(_("Only founders can launch Unicorn."))
    error = None
    if request.method == "POST":
        try:
            state = services.record_launch_click(member)
        except services.IdentityError as e:
            error = str(e)
        else:
            messages.success(request, _("Your click is recorded."))
            return redirect("members:launch")
    return render(
        request,
        "members/launch.html",
        {
            "state": state,
            "error": error,
            "clicked": LaunchClick.objects.filter(member=member).exists(),
            "clicks": LaunchClick.objects.count(),
            "founders": Member.objects.filter(is_founder=True, status=Member.MEMBER).count(),
        },
    )


@login_required
def portfolio(request):
    member = request.member
    if member is None:
        return redirect("members:join_about")
    error = None
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "skill" and request.POST.get("trade_name", "").strip():
            services.add_skill(
                member,
                request.POST["trade_name"],
                request.POST.get("level", "able"),
                request.POST.get("trade_code", ""),
                request.POST.get("description", ""),
            )
        elif action == "delete_skill":
            Skill.objects.filter(member=member, pk=request.POST.get("id") or 0).delete()
        elif action == "availability":
            try:
                services.set_availability(member, request.POST.get("hours_per_week"), request.POST.get("note", ""))
            except services.IdentityError as e:
                error = str(e)
        elif action == "public":
            member.public_profile = bool(request.POST.get("public_profile"))
            member.save(update_fields=["public_profile"])
        elif action == "licence":
            upload = request.FILES.get("document")
            kind = request.POST.get("kind")
            if upload is None or kind not in dict(Licence.KINDS):
                error = _("Please choose the kind of licence and a file.")
            else:
                try:
                    services.submit_licence(member, kind, upload, parse_date(request.POST.get("expires_on", "")))
                except services.FileRejected as e:
                    error = str(e)
        if error is None:
            return redirect("members:portfolio")
    return render(
        request,
        "members/portfolio.html",
        {
            "member": member,
            "skills": member.skills.all(),
            "availability": Availability.objects.filter(member=member).first(),
            "licences": member.licences.all(),
            "levels": Skill.LEVELS,
            "licence_kinds": Licence.KINDS,
            "error": error,
        },
    )


@login_required
def leave_page(request):
    member = request.member
    if member is None:
        return redirect("members:join_about")
    reasons = services.leave_blockers(member)
    if request.method == "POST" and request.POST.get("confirm"):
        try:
            services.leave(member)
        except services.LeaveBlocked as e:
            reasons = e.reasons
        else:
            messages.success(request, _("You have left Unicorn. Your UNIQ stay yours and you can still spend them."))
            return redirect("members:my_account")
    return render(request, "members/leave.html", {"member": member, "reasons": reasons})


@assist_never
@login_required
def delete_page(request):
    member = request.member
    if member is None:
        return redirect("members:join_about")
    reasons = services.leave_blockers(member)
    if request.method == "POST" and request.POST.get("confirm"):
        try:
            services.delete_account(member)
        except services.LeaveBlocked as e:
            reasons = e.reasons
        else:
            auth_logout(request)
            messages.success(request, _("Your account is deleted."))
            return redirect("core:home")
    return render(request, "members/delete.html", {"member": member, "reasons": reasons})


@login_required
@require_POST
def mediator_toggle(request):
    """Volunteer for, or leave, the pool of mediators (P06.T09)."""
    member = request.member
    member.is_mediator = not member.is_mediator
    member.save(update_fields=["is_mediator"])
    return redirect("members:my_account")


@login_required
@require_POST
def suggest_toggle(request):
    """Switch "Suggest me for questions" on or off (P13.T08)."""
    from apps.reputation import services as reputation

    reputation.set_suggestions(request.member, not request.member.suggest_me)
    return redirect("members:my_account")


@login_required
@require_POST
def offer_contact(request):
    """A phone number or email to show on my offers, to members only (P15.T25)."""
    services.set_offer_contact(request.member, request.POST.get("contact", ""), bool(request.POST.get("show")))
    messages.success(request, _("Saved."))
    return redirect("members:my_account")


@login_required
@require_POST
def notify_toggle(request):
    """Choose to get every notification by email too (P06.T02)."""
    member = request.member
    member.email_all_notifications = not member.email_all_notifications
    member.save(update_fields=["email_all_notifications"])
    return redirect("members:my_account")
