"""The words of the login library where it speaks to people (P15.T32)."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.models import Authenticator
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _


class AccountAdapter(DefaultAccountAdapter):
    error_messages = {
        **DefaultAccountAdapter.error_messages,
        "incorrect_code": _(
            "This is not the right code. Please look at it again. If you got more than one email, the newest counts."
        ),
        "rate_limited": _("That was very often in a short time. Please wait a few minutes and try again."),
        "email_taken": _("There is an account with this email address already. Please log in with it."),
        "unknown_email": _("We do not know this email address. Is it written correctly?"),
        "same_as_current": _("This is the same address as before. Please write another one."),
        "duplicate_email": _("This address is on your list already."),
        "account_inactive": _("This account is closed. Nobody can log in with it any more."),
        "cannot_remove_primary_email": _(
            "Unicorn writes to this address. Choose another one for that first, then you can take this one off."
        ),
        "unverified_primary_email": _("Please confirm this address first: we send a code there."),
        "max_email_addresses": _("You can have up to %d addresses. Please take one off first."),
        "too_many_login_attempts": _("That was wrong too often. Please wait a few minutes and try again."),
    }


class MFAAdapter(DefaultMFAAdapter):
    """Logging in with a face, a finger or the lock of a phone (P15.T35)."""

    error_messages = {
        **DefaultMFAAdapter.error_messages,
        "incorrect_code": _("This is not the right code. Please look at it again. Each emergency code works once."),
        "unverified_email": _("Please confirm your email address first."),
        "cannot_generate_recovery_codes": _(
            "You need emergency codes only when a phone or computer is set up. Please do that first."
        ),
    }

    def generate_authenticator_name(self, user, type) -> str:
        n = Authenticator.objects.filter(user_id=user.pk, type=type).count()
        return gettext("my phone or computer") if n == 0 else gettext("my device number %(n)s") % {"n": n + 1}
