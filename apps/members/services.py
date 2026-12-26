import calendar
import json
import secrets
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils.translation import gettext as _

from .models import Member

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_number() -> str:
    chars = "".join(secrets.choice(CROCKFORD) for _ in range(8))
    return f"M-{chars[:4]}-{chars[4:]}"


def create_applicant(user, display_name, country, currency="EUR", postcode="") -> Member:
    """Make a Member with a unique random number (retry on collision)."""
    for _attempt in range(10):
        try:
            with transaction.atomic():
                return Member.objects.create(
                    user=user,
                    number=new_number(),
                    display_name=display_name,
                    country=country.upper(),
                    currency=currency.upper(),
                    postcode=postcode,
                )
        except IntegrityError:
            if Member.objects.filter(user=user).exists():
                raise
    raise RuntimeError("could not make a unique member number")


def is_verified(member) -> bool:
    """HF-13: only a member with status `member` may vote, hold fund euros, confirm or be drawn."""
    return member is not None and member.status == Member.MEMBER


def active_members():
    return Member.objects.filter(status=Member.MEMBER)


def sign(member, template, method, context=None):
    """Record that a member signed a contract text, with the text's hash."""
    from apps.core import audit

    from .models import Signature

    with transaction.atomic():
        signature = Signature.objects.create(
            template=template,
            member=member,
            text_sha256=template.sha256,
            method=method,
            context=context or {},
        )
        audit.record(member.number, "contract.signed", signature, kind=template.kind, version=template.version)
        if template.kind == "membership" and member.joined_at is None:
            member.joined_at = signature.signed_at
            member.save(update_fields=["joined_at"])
            if verification_waived(member):  # staging only (apps/operators): signing is enough there
                try_verify(member)
        return signature


# --- Encrypted personal data and private files (HF-14) ---

PRIVATE_FIELDS = (
    "legal_name",
    "street",
    "city",
    "phone",
    "birth_date",
    "iban",
    "bic",
    "bank_name",
    "net_hourly_wage_eur",
    "offer_contact",  # a phone number or email the member chooses to show on their offers (P15.T25)
)
MAX_FILE_BYTES = 10 * 1024 * 1024
ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png"}


class FileRejected(ValueError):
    """The uploaded file is too big or of a type that is not allowed."""


def get_private(member) -> dict:
    from . import crypto
    from .models import MemberPrivate

    try:
        row = MemberPrivate.objects.filter(member=member).first()
        if row is None:
            crypto._member_fernet(member)  # raises if the key is destroyed
            return {}
        return json.loads(crypto.decrypt_for(member, row.blob))
    except crypto.KeyDestroyed:
        return {"deleted": True}


def set_private(member, **fields) -> dict:
    """Merge fields into the member's encrypted personal data."""
    from . import crypto
    from .models import MemberPrivate

    unknown = set(fields) - set(PRIVATE_FIELDS)
    if unknown:
        raise ValueError(f"unknown private fields: {', '.join(sorted(unknown))}")
    with transaction.atomic():
        row = MemberPrivate.objects.select_for_update().filter(member=member).first()
        data = json.loads(crypto.decrypt_for(member, row.blob)) if row else {}
        data.update(fields)
        blob = crypto.encrypt_for(member, json.dumps(data).encode("utf-8"))
        if row is None:
            MemberPrivate.objects.create(member=member, blob=blob)
        else:
            row.blob = blob
            row.save()
    update_hashes(member)
    return data


def store_private_file(member, uploaded_file, kind):
    from . import crypto
    from .models import PrivateFile

    content = uploaded_file.read()
    if len(content) > MAX_FILE_BYTES:
        raise FileRejected(_("This file is too big. It may have up to 10 MB."))
    if uploaded_file.content_type not in ALLOWED_TYPES:
        raise FileRejected(_("This kind of file does not work here. Please take a photo (JPEG or PNG) or a PDF."))
    root = Path(settings.PRIVATE_MEDIA_ROOT)
    rel = f"{member.number}/{secrets.token_hex(16)}.bin"
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(crypto.encrypt_for(member, content))
    return PrivateFile.objects.create(
        owner=member,
        kind=kind,
        path=rel,
        name_enc=crypto.encrypt_for(member, uploaded_file.name.encode("utf-8")),
        size=len(content),
        content_type=uploaded_file.content_type,
    )


def read_private_file(pf):
    """Return (original name, bytes). Raises KeyDestroyed after shredding."""
    from . import crypto

    name = crypto.decrypt_for(pf.owner, pf.name_enc).decode("utf-8")
    data = crypto.decrypt_for(pf.owner, (Path(settings.PRIVATE_MEDIA_ROOT) / pf.path).read_bytes())
    return name, data


def can_view_file(viewer, pf) -> bool:
    if viewer is None:
        return False
    if viewer.pk == pf.owner_id:
        return True
    return _is_seated_for_licence(viewer, pf) or _is_public_forecast(pf)


def _is_public_forecast(pf) -> bool:
    """A forecast attached to a vote of all members is public attachment: every member may read it."""
    if pf.kind != "other":
        return False
    from apps.tickets.models import Ticket
    from apps.votes.models import Referendum

    if Referendum.objects.filter(forecast=pf).exists():
        return True
    from apps.macro.models import Forecast

    if Forecast.objects.filter(file=pf).exists():  # a forecast attached to a ticket is open to every member
        return True
    return any(
        (t.action_payload or {}).get("forecast_id") == pf.pk for t in Ticket.objects.filter(type="hard_frame_change")
    )


def _is_seated_for_licence(viewer, pf) -> bool:
    """The confirmers seated on a licence or benefit ticket may open its documents while the ticket is open
    (P06.T07, P08.T09). Nobody else sees them."""
    from apps.tickets.models import Seat

    seats = Seat.objects.filter(
        member=viewer,
        replaced=False,
        confirmation__ticket__type__in=(
            "verify_licence",
            "benefit_claim",
            "guarantee_claim",
            "pension_unable_to_work",
        ),
        confirmation__ticket__status__in=("open", "confirming", "panel"),
    ).values_list("confirmation__ticket__action_payload", flat=True)
    return any(
        (payload or {}).get("document_id") == pf.pk or pf.pk in ((payload or {}).get("document_ids") or [])
        for payload in seats
    )


def set_offer_contact(member, contact, show):
    """A phone number or email to show on the member's offers, to members only (owner, 2026-12-20, P15.T25).

    It is kept with the encrypted personal data (HF-14); the switch only says whether to show it.
    """
    from apps.core import audit

    contact = (contact or "").strip()[:120]
    with transaction.atomic():
        set_private(member, offer_contact=contact)
        member.show_offer_contact = bool(show and contact)
        member.save(update_fields=["show_offer_contact"])
        audit.record(member.number, "member.offer_contact", member, shown=member.show_offer_contact)
    return member


def shred(member) -> None:
    from . import crypto

    crypto.shred_key(member)


# --- Identity: one person, one account (HF-13, docs/08 section 2) ---

VERIFIED_HOOKS: list = []  # other apps add functions f(member); P02 opens the accounts

# Functions f(member) -> bool. If one says True, a member who signed the contract is verified without vouches or an
# in-person check. Only `apps.operators` adds one, and it says True only on staging while the operator has switched
# verification off (owner's decision of 2026-12-20). In production the list's function always says False (HF-13).
VERIFICATION_WAIVERS: list = []


def verification_waived(member) -> bool:
    return any(waiver(member) for waiver in VERIFICATION_WAIVERS)


class IdentityError(ValueError):
    """An identity action is not allowed. The message is plain words for the member."""


def _month_start():
    from django.utils import timezone

    now = timezone.localtime()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def vouch(voucher, vouchee, statement):
    from apps.core import audit
    from apps.rules.services import get_param

    from .models import InPersonCheck, Vouch

    if voucher.pk == vouchee.pk:
        raise IdentityError(_("This is your own number. You cannot confirm yourself."))
    if not is_verified(voucher):
        raise IdentityError(_("Only members can confirm that they know somebody."))
    if not statement.strip():
        raise IdentityError(_("Please write in a few words how you know this person."))
    if InPersonCheck.objects.filter(helper=voucher, member=vouchee).exists():
        raise IdentityError(
            _("You have checked the ID of this person. So two others have to confirm that they know them.")
        )
    with transaction.atomic():
        limit = get_param("membership.vouches_per_voucher_per_month")
        if Vouch.objects.filter(voucher=voucher, created_at__gte=_month_start()).count() >= limit:
            raise IdentityError(
                _("You can confirm only %(n)s people each month. Please wait until next month.") % {"n": limit}
            )
        if Vouch.objects.filter(voucher=voucher, vouchee=vouchee).exists():
            raise IdentityError(_("You have confirmed this person already."))
        v = Vouch.objects.create(voucher=voucher, vouchee=vouchee, statement=statement)
        audit.record(voucher.number, "vouch", v, vouchee=vouchee.number)
    try_verify(vouchee)
    return v


def record_in_person_check(helper, member, seen_on, town):
    from apps.core import audit

    from .models import InPersonCheck, Vouch

    if helper.pk == member.pk:
        raise IdentityError(_("This is your own number. You cannot check yourself."))
    if not (is_verified(helper) and helper.is_identity_helper):
        raise IdentityError(_("Only members who check IDs can write this down."))
    if Vouch.objects.filter(voucher=helper, vouchee=member).exists():
        raise IdentityError(_("You have confirmed that you know this person. So somebody else has to check their ID."))
    if not town.strip():
        raise IdentityError(_("Please write the town where you met."))
    with transaction.atomic():
        check = InPersonCheck.objects.create(helper=helper, member=member, seen_on=seen_on, town=town)
        audit.record(helper.number, "in_person_check", check, member=member.number)
    try_verify(member)
    return check


def try_verify(member) -> bool:
    """Make the member verified once they have enough vouches and, if required, an in-person check."""
    from apps.rules.services import get_param

    from .models import InPersonCheck, Member, Vouch

    with transaction.atomic():
        member = Member.objects.select_for_update().get(pk=member.pk)
        if member.status != Member.APPLICANT:
            return False
        if verification_waived(member):  # staging only, see VERIFICATION_WAIVERS
            if member.joined_at is None:  # the contract makes a member; it is never waived
                return False
            make_verified(member, "system", how="staging: verification switched off")
            return True
        if Vouch.objects.filter(vouchee=member).count() < get_param("membership.vouches_needed"):
            return False
        if get_param("membership.in_person_check") and not InPersonCheck.objects.filter(member=member).exists():
            return False
        make_verified(member, "system")
    return True


def make_verified(member, actor_ref, **why):
    """Turn a locked applicant into a verified member and open what members have (VERIFIED_HOOKS).

    Callers check the rules first: `try_verify` (HF-13), and on staging the operator's "verify by hand"."""
    from django.utils import timezone

    from apps.core import audit

    from .models import Member

    member.status = Member.MEMBER
    member.verified_at = timezone.now()
    member.save(update_fields=["status", "verified_at"])
    audit.record(actor_ref, "member.verified", member, number=member.number, **why)
    for hook in VERIFIED_HOOKS:
        hook(member)
    return member


def _normalise(kind, value):
    value = str(value)
    if kind == "email":
        return value.strip().lower()
    if kind == "phone":
        return "".join(ch for ch in value if ch.isdigit())
    if kind == "iban":
        return "".join(value.split()).upper()
    return " ".join(value.lower().split())


def wanted_hashes(member) -> dict:
    """The values whose hashes find a second account of the same person: kind -> raw value."""
    private = get_private(member)
    wanted = {"email": member.user.email}
    for kind in ("phone", "iban"):
        if private.get(kind):
            wanted[kind] = private[kind]
    if private.get("legal_name") and private.get("birth_date"):
        wanted["name_birth"] = f"{private['legal_name']}|{private['birth_date']}"
    return wanted


def hash_of(kind, raw) -> str:
    from apps.core.hashing import hmac_hex

    return hmac_hex(f"{kind}:{_normalise(kind, raw)}")


def update_hashes(member):
    """Recompute the member's duplicate-detection hashes; flag a match with another member."""
    from apps.core import audit

    from .models import Member, MemberHash

    wanted = wanted_hashes(member)
    with transaction.atomic():
        MemberHash.objects.filter(member=member).delete()
        for kind, raw in wanted.items():
            digest = hash_of(kind, raw)
            MemberHash.objects.create(member=member, kind=kind, value=digest)
            if MemberHash.objects.filter(kind=kind, value=digest).exclude(member=member).exists():
                audit.record("system", "duplicate_suspected", member, kind=kind)
                other = (
                    MemberHash.objects.filter(kind=kind, value=digest)
                    .exclude(member=member)
                    .select_related("member")
                    .first()
                    .member
                )
                from apps.tickets import briefs

                newer, older = (member, other) if member.pk > other.pk else (other, member)
                briefs.duplicate_suspected(newer, older, kind)
                if member.status != Member.MEMBER:
                    Member.objects.filter(pk=member.pk).update(status=Member.APPLICANT)


# --- Joining (docs/02 section 3: founders, then a trial year) ---


class TooYoung(ValueError):
    pass


def age_on(birth_date, today):
    return today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))


def _add_months(moment, months):
    month_index = moment.month - 1 + months
    year, month = moment.year + month_index // 12, month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return moment.replace(year=year, month=month, day=min(moment.day, last_day))


def trial_ends_at():
    """When the founders' trial year ends, or None if Unicorn has not launched."""
    from apps.rules.services import get_param

    from .models import SiteState

    launched = SiteState.get().launched_at
    if launched is None:
        return None
    return _add_months(launched, get_param("membership.trial_months"))


def in_trial_year(now=None) -> bool:
    from django.utils import timezone

    ends = trial_ends_at()
    return ends is not None and (now or timezone.now()) < ends


def create_member_from_about(user, data):
    """Create the applicant and store the private fields. Raises TooYoung for people under the minimum age."""
    from django.utils import timezone

    from apps.rules.services import get_param

    if age_on(data["birth_date"], timezone.localdate()) < get_param("membership.min_age"):
        raise TooYoung(_("You must be 18 or older to join."))
    with transaction.atomic():
        member = create_applicant(user, data["display_name"], data["country"], data["currency"], data["postcode"])
        member.receives_benefits = data["receives_benefits"]
        member.save(update_fields=["receives_benefits"])
        private = {"legal_name": data["legal_name"], "birth_date": data["birth_date"].isoformat()}
        if data.get("phone"):
            private["phone"] = data["phone"]
        set_private(member, **private)
    return member


def add_to_waitlist(email):
    from .models import Waitlist

    return Waitlist.objects.get_or_create(email=email.strip().lower())[0]


def purge_waitlist(now=None):
    """Delete waitlist entries that were invited, or are older than 24 months."""
    from django.utils import timezone

    from .models import Waitlist

    now = now or timezone.now()
    old = Waitlist.objects.filter(created_at__lt=_add_months(now, -24))
    invited = Waitlist.objects.filter(invited_at__isnull=False)
    count = old.count() + invited.exclude(pk__in=old).count()
    old.delete()
    invited.delete()
    return count


def record_launch_click(member):
    """A founder clicks "Unicorn launches". Unicorn launches once every founder has clicked."""
    from django.utils import timezone

    from apps.core import audit
    from apps.rules.services import get_param

    from .models import LaunchClick, Member, SiteState

    if not member.is_founder:
        raise IdentityError(_("Only founders can launch Unicorn."))
    with transaction.atomic():
        state = SiteState.objects.select_for_update().get_or_create(pk=1)[0]
        if state.launched_at:
            return state
        founders = Member.objects.filter(is_founder=True, status=Member.MEMBER)
        if founders.count() < get_param("membership.founders_target"):
            raise IdentityError(_("Unicorn can start when all founders are members."))
        LaunchClick.objects.get_or_create(member=member)
        audit.record(member.number, "launch.click")
        clicked = LaunchClick.objects.filter(member__in=founders).count()
        if clicked == founders.count():
            state.launched_at = timezone.now()
            state.save()
            audit.record("system", "launched")
        return state


# --- Work portfolio and licences (docs/06 section 3, HF-17) ---


def add_skill(member, trade_name, level="able", trade_code="", description=""):
    """A trade the member can do, shown in the portfolio. Never used to rank or assign work (HF-10)."""
    from .models import Skill

    trade_name = (trade_name or "").strip()[:80]
    if not trade_name:
        raise IdentityError(_("Please write what you can do."))
    return Skill.objects.create(
        member=member,
        trade_name=trade_name,
        trade_code=(trade_code or "").strip()[:16],
        description=description or "",
        level=level if level in dict(Skill.LEVELS) else "able",
    )


def set_availability(member, hours_per_week, note=""):
    """How many hours a week the member could give to Unicorn (0 to 168)."""
    from decimal import InvalidOperation

    from apps.core import money

    from .models import Availability

    try:
        hours = money.typed(hours_per_week or "0")
    except InvalidOperation:
        hours = None
    if hours is None or not (0 <= hours <= 168):
        raise IdentityError(_("Please write the hours as a number, for example 5. A week has 168 hours."))
    return Availability.objects.update_or_create(
        member=member, defaults={"hours_per_week": hours, "note": (note or "")[:200]}
    )[0]


def has_verified_licence(member, kind, today=None) -> bool:
    from django.db.models import Q
    from django.utils import timezone

    from .models import Licence

    today = today or timezone.localdate()
    return (
        Licence.objects.filter(member=member, kind=kind, status="verified")
        .filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today))
        .exists()
    )


def submit_licence(member, kind, uploaded_file, expires_on=None):
    """Store the licence document privately; status `submitted` until confirmers verify it (P06)."""
    from apps.core import audit

    from .models import Licence

    with transaction.atomic():
        pf = store_private_file(member, uploaded_file, "licence")
        licence = Licence.objects.create(member=member, kind=kind, document=pf, expires_on=expires_on)
        audit.record(member.number, "licence.submitted", licence, kind=kind)
        from apps.tickets import briefs

        briefs.verify_licence(licence)  # two random confirmers check it
        return licence


# --- Leaving and deleting (HF-8: UNIQ are never taken away; HF-14: deletable) ---

# Other apps add to both. A check only answers: the pages ask it each time somebody opens them (P15.T39).
LEAVE_CHECKS: list = []  # check(member) -> list[str]: what has to be finished first, in plain words
LEAVE_STEPS: list = []  # step(member): what is ended or passed on when somebody really leaves


class LeaveBlocked(ValueError):
    def __init__(self, reasons):
        self.reasons = reasons
        super().__init__("; ".join(reasons))


def leave_blockers(member) -> list:
    """What somebody has to finish before they can leave. Asking changes nothing."""
    reasons = []
    for check in LEAVE_CHECKS:
        reasons.extend(check(member))
    return reasons


def leave(member):
    """Become a former member. The UNIQ account stays: former members can still spend (HF-8)."""
    from django.utils import timezone

    from apps.core import audit

    from .models import Member

    with transaction.atomic():
        member = Member.objects.select_for_update().get(pk=member.pk)
        if member.status == Member.FORMER:
            return member
        reasons = leave_blockers(member)
        if reasons:
            raise LeaveBlocked(reasons)
        for step in LEAVE_STEPS:
            step(member)
        member.status = Member.FORMER
        member.left_at = timezone.now()
        member.save(update_fields=["status", "left_at"])
        audit.record(member.number, "member.left", member)
        return member


def erase_traces(member, old_email=""):
    """Remove everything personal about a deleted member. Safe to run twice (it is also run after a restore).

    The Member row and number stay: the books need them. Comments and tickets keep their text, which belongs to the
    record of decisions, and show the author as "Former member <number>".
    """
    from pathlib import Path

    from allauth.account.models import EmailAddress
    from allauth.mfa.models import Authenticator
    from django.conf import settings

    from apps.privacy import export
    from apps.privacy.models import DataExport
    from apps.tickets.models import Notification

    from .models import Availability, MemberHash, PrivateFile, Skill, Waitlist

    shred(member)
    MemberHash.objects.filter(member=member).delete()
    user = member.user
    old_email = old_email or ""
    if old_email:
        Waitlist.objects.filter(email__iexact=old_email).delete()
    user.email = f"deleted-{member.number}@invalid"
    user.is_active = False
    user.set_unusable_password()
    user.save()
    EmailAddress.objects.filter(user=user).delete()
    Authenticator.objects.filter(user=user).delete()
    Notification.objects.filter(member=member).delete()
    from apps.market.models import Job

    Job.objects.filter(customer=member).update(note="", dispute_text="")  # their own words (P15.T23)
    Skill.objects.filter(member=member).delete()
    Availability.objects.filter(member=member).delete()
    from apps.catalogue.models import WorkDraft

    WorkDraft.objects.filter(member=member).delete()  # work they never published (P15.T33)
    root = Path(settings.PRIVATE_MEDIA_ROOT)
    for pf in PrivateFile.objects.filter(owner=member).exclude(path=""):
        (root / pf.path).unlink(missing_ok=True)
        pf.path = ""
        pf.save(update_fields=["path"])
    export.delete_files(member)
    DataExport.objects.filter(member=member).delete()
    from apps.market.models import Message

    Message.objects.filter(author=member).update(text="")  # their own words (P15.T25)
    member.display_name = f"Former member {member.number}"
    member.postcode = ""
    member.public_profile = False
    member.show_offer_contact = False
    member.deleted = True
    member.save(update_fields=["display_name", "postcode", "public_profile", "show_offer_contact", "deleted"])


def delete_account(member):
    """Destroy the member's key and personal data completely. The Member row and number stay: the books need them."""
    from django.utils import timezone

    from apps.core import audit
    from apps.privacy.models import DeletionRecord

    from .models import Member

    with transaction.atomic():
        member = leave(member)
        old_email = member.user.email
        erase_traces(member, old_email)
        DeletionRecord.objects.get_or_create(member_number=member.number, defaults={"deleted_at": timezone.now()})
        audit.record(member.number, "member.deleted", member)
        return Member.objects.get(pk=member.pk)


def suspend(member, reason):
    """Suspend an account (a proven duplicate). The UNIQ account stays (HF-8)."""
    from apps.core import audit

    from .models import Member

    with transaction.atomic():
        member = Member.objects.select_for_update().get(pk=member.pk)
        if member.status == Member.SUSPENDED:
            return member
        member.status = Member.SUSPENDED
        member.save(update_fields=["status"])
        audit.record("system", "member.suspended", member, reason=reason)
        return member


def has_reached_pension_age(member) -> bool:
    """Whether the member has reached pension age, from the birth date in their private data.

    A missing birth date means False, and the member is asked to add it (P09.T07)."""
    from datetime import date

    from django.utils import timezone

    from apps.rules.services import get_param

    # OWNER-CHECK: which pension age applies to members outside Germany?
    birth = get_private(member).get("birth_date")
    if not birth:
        return False
    try:
        born = date.fromisoformat(str(birth))
    except ValueError:
        return False
    return age_on(born, timezone.localdate()) >= get_param("economy.pension.age")


# --- What still has to happen before somebody is a verified member (P15.T31, T32) ---


def joining_steps(member) -> list[dict]:
    """The steps of joining in simple words, each done or not. The rules themselves are in `try_verify`."""
    from django.urls import reverse

    from apps.rules.services import get_param

    needed = get_param("membership.vouches_needed")
    vouches = member.vouches_received.count()
    seen = member.checks_received.exists()
    steps = [
        {
            "title": _("Your email address is confirmed"),
            "line": "",
            "done": True,
            "url": "",
        },
        {
            "title": _("The contract is signed") if member.joined_at else _("Sign the contract"),
            "line": _("It says what you and Unicorn promise each other."),
            "done": member.joined_at is not None,
            "url": reverse("members:contract"),
        },
    ]
    if verification_waived(member):
        return steps
    steps.append(
        {
            "title": _("%(n)s members confirm that they know you") % {"n": needed}
            if vouches < needed
            else _("%(n)s members have confirmed that they know you") % {"n": needed},
            "line": _("%(have)s of %(n)s did so far. Give them your member number: %(number)s")
            % {"have": min(vouches, needed), "n": needed, "number": member.number},
            "done": vouches >= needed,
            "url": "",
        }
    )
    if get_param("membership.in_person_check"):
        steps.append(
            {
                "title": _("Your ID was checked") if seen else _("Meet a member who checks IDs"),
                "line": _("In person, with your ID card. They only write down that they saw you, never its number."),
                "done": seen,
                "url": "",
            }
        )
    return steps
