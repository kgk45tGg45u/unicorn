"""Pages for helping a member without a device (P13.T10)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.core.decorators import sensitive_action
from apps.core.markdown import render as markdown
from apps.rules.services import get_param

from . import assist_services as svc
from . import deeds
from .assist import SESSION_KEY, assist_exempt
from .models import AssistConsent, ContractTemplate, Member


def _real(request):
    return request.real_member


def _go_home():
    return redirect("members:assist")


def _with_words(consent):
    """The consent, with what it allows written in words: "order things, enter their hours"."""
    names = dict(AssistConsent.SCOPES)
    consent.allowed = ", ".join(str(names[s]) for s in consent.scopes if s in names)
    return consent


@assist_exempt
@login_required
def home(request):
    me = _real(request)
    if me is None:
        return redirect("members:join_about")
    template = ContractTemplate.objects.filter(kind="assist_consent", is_current=True).first()
    about_me = svc.consents_about(me)
    return render(
        request,
        "members/assist.html",
        {
            "me": me,
            "active": [_with_words(c) for c in svc.active_consents_of(me)],
            "open": [_with_words(c) for c in svc.open_consents_of(me) if not svc.is_active(c)],
            "to_sign": [_with_words(c) for c in about_me if not svc.is_active(c) and c.paper_copy_id is None],
            "about_me": [_with_words(c) for c in about_me if svc.is_active(c) or c.paper_copy_id is not None],
            "to_witness": [_with_words(c) for c in svc.waiting_for_witness(me)],
            "paper_summaries": svc.paper_summaries_for(me),
            "scopes": AssistConsent.SCOPES,
            "text": markdown(template.body_md) if template else "",
            "longest": get_param("governance.assist.max_months"),
            "acting_for": request.acting_consent,
        },
    )


@assist_exempt
@login_required
@require_POST
def start(request):
    me = _real(request)
    member = Member.objects.filter(number=request.POST.get("number", "").strip().upper(), deleted=False).first()
    try:
        if member is None:
            raise svc.AssistError(_("There is no member with this number. Please look at it again."))
        svc.start(me, member, request.POST.getlist("scopes"), request.POST.get("months") or None)
        messages.success(
            request,
            _("Saved. Now the person has to sign it: here on this device, or on paper."),
        )
    except svc.AssistError as e:
        messages.error(request, str(e))
    return _go_home()


@assist_exempt
@sensitive_action
@require_POST
def sign(request, pk):
    consent = get_object_or_404(AssistConsent, pk=pk)
    try:
        svc.sign_in_app(consent, _real(request))
        messages.success(
            request, _("Thank you. %(who)s can now do these things for you.") % {"who": consent.helper.display_name}
        )
    except svc.AssistError as e:
        messages.error(request, str(e))
    return _go_home()


@assist_exempt
@login_required
@require_POST
def paper(request, pk):
    consent = get_object_or_404(AssistConsent, pk=pk)
    upload = request.FILES.get("scan")
    try:
        if upload is None:
            raise svc.AssistError(_("Please choose a photo or a scan of the signed paper."))
        svc.attach_paper(consent, _real(request), upload)
        messages.success(
            request, _("The paper is saved. Now a member who checks IDs asks the person, and confirms it.")
        )
    except (svc.AssistError, ValueError) as e:
        messages.error(request, str(e))
    return _go_home()


@assist_exempt
@sensitive_action
@require_POST
def witness(request, pk):
    consent = get_object_or_404(AssistConsent, pk=pk)
    try:
        svc.witness_paper(consent, _real(request))
        messages.success(request, _("Thank you. The signed paper is confirmed."))
    except svc.AssistError as e:
        messages.error(request, str(e))
    return _go_home()


@assist_exempt
@login_required
@require_POST
def revoke(request, pk):
    consent = get_object_or_404(AssistConsent, pk=pk)
    try:
        svc.revoke(consent, _real(request))
        if request.session.get(SESSION_KEY) == consent.pk:
            request.session.pop(SESSION_KEY, None)
        messages.success(request, _("It has ended. Nobody can do anything with it any more."))
    except svc.AssistError as e:
        messages.error(request, str(e))
    return _go_home()


@assist_exempt
@login_required
@require_POST
def act(request, pk):
    consent = svc.consent_for_helper(_real(request), pk)
    if consent is None:
        messages.error(
            request,
            _("You cannot do anything for this person at the moment. Perhaps it is not signed yet, or it has ended."),
        )
        return _go_home()
    request.session[SESSION_KEY] = consent.pk
    return redirect("/")


@assist_exempt
@login_required
@require_POST
def stop(request):
    request.session.pop(SESSION_KEY, None)
    messages.success(request, _("What you do now, you do for yourself again."))
    return _go_home()


@login_required
def done_for_me(request):
    if request.member is None:
        return redirect("members:join_about")
    return render(request, "members/done_for_me.html", {"rows": deeds.told(svc.done_for(request.member))})
