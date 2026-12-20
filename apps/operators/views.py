"""The operators' pages. They live under the admin's secret path, so `AdminGateMiddleware` lets only staff in
(with a passkey, except on staging). The staging pages answer "not found" everywhere else."""

from django.contrib import admin, messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from . import services


def _context(request, **extra):
    return {**admin.site.each_context(request), **extra}


def _need_staging_operator(request):
    if not services.on_staging() or not services.is_operator(request.user):
        raise Http404


def staging_home(request):
    """Staging: new members' verification (switch and by hand)."""
    from apps.members.models import Member

    _need_staging_operator(request)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "verification":
                off = request.POST.get("value") == "off"
                count = services.set_verification(request.user, off)
                if off:
                    messages.success(
                        request,
                        _("Verification is off: people are verified when they sign the contract. %(n)s verified now.")
                        % {"n": count},
                    )
                else:
                    messages.success(request, _("Verification is on: new people need vouches and a check again."))
            elif action == "verify":
                number = request.POST.get("number", "").strip().upper()
                member = Member.objects.filter(number=number, deleted=False).first()
                if member is None:
                    raise services.OperatorError(_("We could not find a member with that number."))
                services.verify_by_hand(request.user, member)
                messages.success(request, _("%(name)s is verified now.") % {"name": member.display_name})
        except services.OperatorError as e:
            messages.error(request, str(e))
        return redirect("operators:staging")
    waiting = list(services.waiting_applicants()[:300])
    return render(
        request,
        "operators/staging.html",
        _context(
            request,
            title=_("Staging operator"),
            verification_off=services.verification_is_off(),
            signed=[m for m in waiting if m.joined_at],
            unsigned=[m for m in waiting if not m.joined_at],
        ),
    )
