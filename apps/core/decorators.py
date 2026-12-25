import time
from functools import wraps

from allauth.account import app_settings
from allauth.account.authentication import get_authentication_records
from allauth.account.decorators import reauthentication_required


def checked_recently(request) -> bool:
    """Whether this person logged in, or answered the extra check, within the last 15 minutes (owner, 2026-12-25).

    The login library itself counts only the extra check. So the pages on which people change how they log in still
    ask for it: whoever gets in there keeps a way in for good.
    """
    records = get_authentication_records(request, request.user) if request.user.is_authenticated else []
    return bool(records) and time.time() - records[-1]["at"] < app_settings.REAUTHENTICATION_TIMEOUT


def sensitive_action(view=None, **kwargs):
    """Require a login or the extra check within the last 15 minutes (ACCOUNT_REAUTHENTICATION_TIMEOUT).

    Use it for approving hours, confirming payments, voting, signing, changing bank details
    and holder actions (docs/08 section 3).
    """
    if view is None:
        return lambda v: sensitive_action(v, **kwargs)
    guarded = reauthentication_required(view, **kwargs)

    @wraps(view)
    def checked(request, *args, **kw):
        return (view if checked_recently(request) else guarded)(request, *args, **kw)

    return checked
