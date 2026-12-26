import io

from django.contrib import messages
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from apps.core import countries
from apps.core.markdown import render as markdown
from apps.plan import services as plan_services
from apps.rules.services import get_param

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


def _refused(request, why):
    return render(request, "403.html", {"message": why}, status=403)


def _day(text):
    """A day from a date field, or None when it is empty or does not exist (31 February)."""
    try:
        return parse_date(text or "")
    except ValueError:
        return None


def no_password(request):
    """The login library has pages for passwords. Unicorn stores none (docs/08 section 3), so they lead elsewhere."""
    messages.info(
        request,
        _("There are no passwords in Unicorn. You log in with a code from your email, or with your face or finger."),
    )
    return redirect("members:my_account" if request.user.is_authenticated else "account_login")


@login_required
def my_account(request):
    member = request.member
    if member is None:
        return redirect("members:join_about")
    applicant = member.status == Member.APPLICANT
    return render(
        request,
        "members/my_account.html",
        {
            "member": member,
            "missing": [s for s in services.joining_steps(member) if not s["done"]] if applicant else [],
            "country": countries.name_of(member.country),
            "vouches": member.vouches_received.select_related("voucher"),
            "checks": member.checks_received.select_related("helper"),
            "offer_contact": services.get_private(member).get("offer_contact", ""),
            **_reputation_context(member),
        },
    )


def _reputation_context(member):
    from apps.reputation import services as reputation

    return {
        "helpful_count": reputation.helpful_count(member),
        "helpful_months": get_param("reputation.window_months"),
        "my_topics": [{"name": reputation.topic_name(t.topic), "score": t.score} for t in reputation.my_topics(member)],
    }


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
            "free": Availability.objects.filter(member=member).first() if member.public_profile else None,
            "units": _workplaces(member) if member.public_profile else [],
            "hidden": hidden,
        },
    )


def _workplaces(member) -> list:
    """Where somebody works at the moment, for their public page (docs/06 section 3)."""
    rows = member.unit_memberships.filter(left_at__isnull=True).exclude(unit__status__in=["closed", "merged"])
    return [m.unit for m in rows.exclude(unit__kind="coordination").select_related("unit")]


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
        return _refused(request, _("This file is private. Only the person it belongs to can open it."))
    try:
        name, data = services.read_private_file(pf)
    except crypto.KeyDestroyed:
        raise Http404 from None
    return FileResponse(io.BytesIO(data), as_attachment=True, filename=name, content_type=pf.content_type)


@login_required
def vouch_page(request):
    member = request.member
    if member is None or not services.is_verified(member):
        return _refused(request, _("You can do this as soon as you are a member yourself."))
    error = None
    if request.method == "POST":
        target = Member.objects.filter(number=request.POST.get("number", "").strip().upper(), deleted=False).first()
        if target is None:
            error = _("There is no member with this number. Please look at it again.")
        else:
            try:
                services.vouch(member, target, request.POST.get("statement", ""))
            except services.IdentityError as e:
                error = str(e)
            else:
                messages.success(
                    request, _("Thank you. You have confirmed that you know %(who)s.") % {"who": target.display_name}
                )
                return redirect("members:vouch")
    most = get_param("membership.vouches_per_voucher_per_month")
    return render(request, "members/vouch.html", {"error": error, "typed": request.POST, "most": most})


@login_required
def identity_check_page(request):
    member = request.member
    if member is None or not (services.is_verified(member) and member.is_identity_helper):
        return _refused(request, _("Only members who check IDs can open this page."))
    error = None
    if request.method == "POST":
        target = Member.objects.filter(number=request.POST.get("number", "").strip().upper(), deleted=False).first()
        seen_on = _day(request.POST.get("seen_on"))
        if target is None:
            error = _("There is no member with this number. Please look at it again.")
        elif seen_on is None:
            error = _("Please choose the day when you met.")
        else:
            try:
                services.record_in_person_check(member, target, seen_on, request.POST.get("town", ""))
            except services.IdentityError as e:
                error = str(e)
            else:
                messages.success(
                    request, _("Thank you. It is written down that you met %(who)s.") % {"who": target.display_name}
                )
                return redirect("members:identity_check")
    context = {"error": error, "typed": request.POST, "today": timezone.localdate().isoformat()}
    return render(request, "members/identity_check.html", context)


NOTICE_FOREIGN = gettext_lazy(
    "You live outside Germany, and you are welcome. For your work and for what you sell, the laws of your country "
    "count: its taxes, its rules for work and its licences. Unicorn itself is a German association."
)
NOTICE_BENEFITS = gettext_lazy(
    "You get money from the state that depends on how much you have. What you get in Unicorn can count against it, so "
    "please ask the office. We tell you again when you work more than 15 hours a week."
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


@login_required
def launch(request):
    member = request.member
    state = SiteState.get()
    if member is None or not member.is_founder:
        return _refused(request, _("Only the founders can start Unicorn."))
    error = None
    if request.method == "POST":
        try:
            state = services.record_launch_click(member)
        except services.IdentityError as e:
            error = str(e)
        else:
            messages.success(request, _("Thank you. Your answer counts."))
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
    error, action = None, request.POST.get("action") if request.method == "POST" else ""
    if action:
        try:
            said = _change_portfolio(member, action, request)
        except (services.IdentityError, services.FileRejected) as e:
            error = str(e)
        else:
            if said:
                messages.success(request, said)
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
            "works": plan_services.kinds_of_work(),
            "typed": request.POST,
            "wrong": action if error else "",
            "error": error,
        },
    )


def _change_portfolio(member, action, request) -> str:
    """One change on the page "What I can do". Answers with what to say about it."""
    p = request.POST
    if action == "skill":
        skill = services.add_skill(
            member, p.get("trade_name", ""), p.get("level", "able"), p.get("trade_code", ""), p.get("description", "")
        )
        return _("“%(what)s” is on your list now.") % {"what": skill.trade_name}
    if action == "delete_skill":
        Skill.objects.filter(member=member, pk=p["id"] if p.get("id", "").isdigit() else 0).delete()
        return _("It is no longer on your list.")
    if action == "availability":
        services.set_availability(member, p.get("hours_per_week"), p.get("note", ""))
        return _("Saved.")
    if action == "public":
        member.public_profile = bool(p.get("public_profile"))
        member.save(update_fields=["public_profile"])
        return _("Others can see it now.") if member.public_profile else _("Only you can see it now.")
    if action == "licence":
        upload, kind = request.FILES.get("document"), p.get("kind")
        if upload is None or kind not in dict(Licence.KINDS):
            raise services.FileRejected(_("Please choose what the licence is for, and a photo or a file of it."))
        services.submit_licence(member, kind, upload, _day(p.get("expires_on")))
        return _("Thank you. Members chosen at random look at it now. You get a message with the answer.")
    return ""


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
            messages.success(request, _("You have left Unicorn. Your UNIQ stay yours, and you can still use them."))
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
    return render(request, "members/delete.html", {"member": member, "reasons": reasons, "left": _uniq_left(member)})


def _uniq_left(member):
    """The UNIQ somebody still has, their savings among them: nobody can use them after the account is deleted."""
    from apps.ledger import services as ledger
    from apps.ledger.models import Account

    return sum(ledger.balance(a) for a in Account.objects.filter(member=member))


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
