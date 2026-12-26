from allauth.account.signals import user_logged_in
from django.core import mail
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import words


@receiver(user_logged_in)
def send_login_notice(sender, request, user, **kwargs):
    """Tell the member about every new login. No IP address is stored or sent."""
    when = words.at_time(timezone.now())
    mail.send_mail(
        _("Somebody logged in to your Unicorn account"),
        _(
            "Somebody logged in to your Unicorn account: %(when)s.\n\n"
            "Was it you? Then you do not have to do anything.\n\n"
            "If it was not you, please do this now: log in, press Me, then “Log in with my face or finger”, and take "
            "off every phone and computer that is not yours. Then tell the people who run Unicorn."
        )
        % {"when": when},
        None,
        [user.email],
    )
