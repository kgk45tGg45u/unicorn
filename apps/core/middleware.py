"""Small middlewares for the session and the admin (P14.T06)."""

import re
import secrets
import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpResponse
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.utils.translation import gettext as _

from . import logging as unicorn_logging


class IdleSessionMiddleware:
    """A member who has done nothing for 12 hours is logged out. The last activity is kept in the session."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            now = time.time()
            last = request.session.get("last_activity")
            if last is not None and now - last > settings.SESSION_IDLE_SECONDS:
                logout(request)
            else:
                request.session["last_activity"] = now
        return self.get_response(request)


def has_passkey(user) -> bool:
    from allauth.mfa.models import Authenticator

    return Authenticator.objects.filter(user=user, type=Authenticator.Type.WEBAUTHN).exists()


class AdminGateMiddleware:
    """Only staff with a passkey open the admin. Django's own login page sends people to the normal login.

    On staging the login code by email is enough (owner's decision of 2026-12-20, docs/11)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        prefix = f"/{settings.ADMIN_PATH}/"
        if request.path.startswith(prefix):
            user = request.user
            if request.path == f"{prefix}login/" or not user.is_authenticated:
                return redirect(f"/accounts/login/?next={prefix}")
            if not user.is_staff or not user.is_active:
                return self._refused(request, _("This page is only for the people who run Unicorn."))
            if not settings.STAGING and not has_passkey(user):
                return self._refused(
                    request,
                    _(
                        "For this page you have to log in with your face, your finger or your phone lock. "
                        "You set it up on the page “Me”."
                    ),
                )
        return self.get_response(request)

    def _refused(self, request, message):
        body = render_to_string("403.html", {"message": message}, request=request)
        return HttpResponse(body, status=403)


_VALID_ID = re.compile(r"^[A-Za-z0-9\-]{8,64}$")


class RequestIdMiddleware:
    """Gives every request an id (X-Request-ID if it looks like one), for the response and every log line."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        sent = request.META.get("HTTP_X_REQUEST_ID", "")
        request.id = sent if _VALID_ID.match(sent) else secrets.token_hex(8)
        token = unicorn_logging.start_request(request.id)
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request.id
            return response
        finally:
            unicorn_logging.end_request(token)
