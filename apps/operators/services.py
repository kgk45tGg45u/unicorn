"""The operator's powers on staging (owner's decision of 2026-12-20, docs/11).

Everything here first checks `settings.STAGING`. In production the services refuse, the pages answer "not found",
and the verification waiver always says no, so HF-13 and HF-16 hold as written.
"""

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import audit


class OperatorError(ValueError):
    """The operator cannot do this. The message is plain words."""


def on_staging() -> bool:
    return bool(getattr(settings, "STAGING", False))


def need_staging():
    if not on_staging():
        raise OperatorError(_("This exists only on the staging site."))


def is_operator(user) -> bool:
    return bool(user is not None and user.is_authenticated and user.is_active and user.is_staff)


def need_operator(user):
    need_staging()
    if not is_operator(user):
        raise OperatorError(_("Only the people who run this staging site can do this."))


def actor_ref(user) -> str:
    """The operator in the records: their member number, never their email (HF-14)."""
    from apps.members.models import Member

    member = Member.objects.filter(user=user).first()
    return member.number if member is not None else f"staff-{user.pk}"


# --- New members' verification ---


def verification_waiver(member) -> bool:
    """Added to `members.services.VERIFICATION_WAIVERS`. True only on staging while verification is switched off."""
    from .models import StagingState

    return on_staging() and StagingState.get().verification_off


def verification_is_off() -> bool:
    from .models import StagingState

    return on_staging() and StagingState.get().verification_off


def waiting_applicants():
    """People who started joining and are not verified yet: first those who signed the contract."""
    from apps.members.models import Member

    return Member.objects.filter(status=Member.APPLICANT, deleted=False).order_by("joined_at", "pk")


def verify_waiting() -> int:
    """Verify everyone who signed the contract and waits (only while verification is off). Returns how many."""
    from apps.members import services as member_services

    count = 0
    for member in waiting_applicants().filter(joined_at__isnull=False):
        if member_services.try_verify(member):
            count += 1
    return count


def set_verification(user, off: bool) -> int:
    """Switch new members' verification off or on. Switching it off verifies the ones who wait. Returns how many."""
    from .models import StagingState

    need_operator(user)
    with transaction.atomic():
        state = StagingState.objects.select_for_update().get_or_create(pk=1)[0]
        state.verification_off = bool(off)
        state.changed_at = timezone.now()
        state.save(update_fields=["verification_off", "changed_at"])
        audit.record(actor_ref(user), "staging.verification_switched", state, off=bool(off))
    return verify_waiting() if off else 0


def verify_by_hand(user, member):
    """The operator verifies one person who signed the contract, whatever the switch says."""
    from apps.members import services as member_services
    from apps.members.models import Member

    need_operator(user)
    with transaction.atomic():
        member = Member.objects.select_for_update().get(pk=member.pk)
        if member.deleted or member.status != Member.APPLICANT:
            raise OperatorError(_("This person is not waiting to be verified."))
        if member.joined_at is None:
            raise OperatorError(_("This person has not signed the membership contract yet."))
        return member_services.make_verified(member, actor_ref(user), how="by hand on staging")


# --- The democratic defaults, changed directly (staging only) ---


def parse_setting(parameter, raw):
    """Turn what the form sent into a value of the parameter's type. Bounds are checked by `set_param`."""
    from decimal import Decimal, InvalidOperation

    raw = raw if isinstance(raw, str) else str(raw)
    text = raw.strip()
    if parameter.type == "bool":
        if text not in ("true", "false"):
            raise OperatorError(_("Please choose yes or no."))
        return text == "true"
    if parameter.type == "int":
        try:
            return int(text)
        except ValueError:
            raise OperatorError(_("Please enter a whole number.")) from None
    if parameter.type == "decimal":
        try:
            return Decimal(text.replace(",", "."))
        except InvalidOperation:
            raise OperatorError(_("Please enter a number, for example 0.25.")) from None
    if parameter.type == "list":
        return [line.strip() for line in raw.splitlines() if line.strip()]
    return text


def change_setting(user, key, raw, reason):
    """Change a default directly on staging. The hard bounds still hold; the history names the operator."""
    from django.core.exceptions import ValidationError

    from apps.rules import services as rules
    from apps.rules.models import Parameter

    need_operator(user)
    parameter = Parameter.objects.filter(key=key).first()
    if parameter is None:
        raise OperatorError(_("There is no such setting."))
    if not (reason or "").strip():
        raise OperatorError(_("Please write why you change it."))
    value = parse_setting(parameter, raw)
    who = actor_ref(user)
    try:
        with transaction.atomic():
            changed = rules.set_param(
                key,
                value,
                decided_by=f"staging operator {who}"[:32],
                decided_tier="hard",  # the operator stands above every tier, on staging only
                reason=f"Changed directly on staging: {reason.strip()}",
            )
            audit.record(who, "staging.setting_changed", changed, key=key)
    except ValidationError as e:
        raise OperatorError(" ".join(e.messages)) from None
    return changed


def make_operator(email):
    """Give an existing account the operator's rights on staging (the admin pages, read-only, and these powers)."""
    from apps.members.models import User

    need_staging()
    user = User.objects.filter(email__iexact=(email or "").strip(), is_active=True).first()
    if user is None:
        raise OperatorError(_("There is no account with this email address. Sign up on the staging site first."))
    with transaction.atomic():
        user.is_staff = True
        user.is_superuser = True  # sees every table in the admin, which stays read-only for everyone (P14.T06)
        user.save(update_fields=["is_staff", "is_superuser"])
        audit.record(actor_ref(user), "staging.operator_made", user)
    return user
