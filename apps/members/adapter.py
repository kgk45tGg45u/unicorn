"""The words of the login library where it speaks to people (P15.T32)."""

from allauth.account.adapter import DefaultAccountAdapter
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
    }
