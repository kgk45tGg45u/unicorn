"""P15.T11: the staging switch, the operator, verification off, verifying by hand (owner's decision 2026-12-20)."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.core import launch
from apps.core.models import AuditEvent
from apps.ledger.models import Account
from apps.members import services as member_services
from apps.members.models import ContractTemplate, Member, User
from apps.operators import services
from apps.operators.models import StagingState

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def world(db):
    call_command("load_defaults", stdout=StringIO())
    call_command("loaddata", "contracts", verbosity=0)


def applicant(email="new@example.org", name="New"):
    return member_services.create_applicant(User.objects.create_user(email), name, "DE")


def sign(member):
    member_services.sign(member, ContractTemplate.objects.get(kind="membership", is_current=True), "click")
    member.refresh_from_db()
    return member


def operator(email="op@example.org"):
    user = User.objects.create_user(email)
    user.is_staff = True
    user.save()
    member_services.create_applicant(user, "Operator", "DE")
    return user


def test_hf13_waiver_does_nothing_outside_staging(settings):
    settings.STAGING = False
    assert StagingState.get().verification_off  # even with the switch "off" in the table
    member = sign(applicant())
    assert member.status == Member.APPLICANT
    assert not member_services.try_verify(member)
    with pytest.raises(services.OperatorError):
        services.verify_by_hand(operator(), member)
    with pytest.raises(services.OperatorError):
        services.set_verification(operator("op2@example.org"), True)


def test_on_staging_signing_the_contract_verifies_at_once_while_verification_is_off(settings):
    settings.STAGING = True
    member = applicant()
    assert member.status == Member.APPLICANT  # not before the contract
    member = sign(member)
    assert member.status == Member.MEMBER and member.verified_at is not None
    assert Account.objects.filter(member=member, kind=Account.MEMBER).exists()  # what verified members have
    event = AuditEvent.objects.get(verb="member.verified")
    assert event.data["how"] == "staging: verification switched off"


def test_with_verification_switched_on_the_contract_is_not_enough(settings):
    settings.STAGING = True
    services.set_verification(operator(), False)
    assert sign(applicant()).status == Member.APPLICANT


def test_switching_verification_off_verifies_the_ones_who_signed_and_wait(settings):
    settings.STAGING = True
    op = operator()
    services.set_verification(op, False)
    signed, unsigned = sign(applicant("a@example.org")), applicant("b@example.org")
    assert services.set_verification(op, True) == 1
    signed.refresh_from_db()
    unsigned.refresh_from_db()
    assert signed.status == Member.MEMBER and unsigned.status == Member.APPLICANT
    assert AuditEvent.objects.filter(verb="staging.verification_switched").count() == 2


def test_verify_by_hand_needs_the_contract_and_is_recorded_with_the_operators_number(settings):
    settings.STAGING = True
    op = operator()
    services.set_verification(op, False)
    unsigned = applicant("b@example.org")
    with pytest.raises(services.OperatorError, match="not signed"):
        services.verify_by_hand(op, unsigned)
    signed = sign(applicant("a@example.org"))
    services.verify_by_hand(op, signed)
    signed.refresh_from_db()
    assert signed.status == Member.MEMBER
    event = AuditEvent.objects.get(verb="member.verified")
    assert event.actor_ref == op.member.number and event.data["how"] == "by hand on staging"
    with pytest.raises(services.OperatorError, match="not waiting"):
        services.verify_by_hand(op, signed)


def test_only_staff_may_switch_or_verify(settings):
    settings.STAGING = True
    member_user = User.objects.create_user("plain@example.org")
    with pytest.raises(services.OperatorError):
        services.set_verification(member_user, True)


def test_the_operator_page_on_staging_without_a_passkey(settings, client):
    settings.STAGING = True
    op = operator()
    services.set_verification(op, False)
    waiting = sign(applicant())
    client.force_login(op)
    url = reverse("operators:staging")
    page = client.get(url)
    assert page.status_code == 200 and waiting.number in page.content.decode()
    response = client.post(url, {"action": "verify", "number": waiting.number})
    assert response.status_code == 302
    waiting.refresh_from_db()
    assert waiting.status == Member.MEMBER
    client.post(url, {"action": "verification", "value": "off"})
    assert StagingState.get().verification_off
    assert "Staging operator" in client.get("/me/").content.decode()  # the menu shows the way in


def test_outside_staging_the_operator_page_does_not_exist(settings, client):
    from allauth.mfa.models import Authenticator

    settings.STAGING = False
    op = operator()
    Authenticator.objects.create(user=op, type=Authenticator.Type.WEBAUTHN, data={"name": "key"})
    client.force_login(op)
    assert client.get(f"/{settings.ADMIN_PATH}/").status_code == 200
    assert client.get(reverse("operators:staging")).status_code == 404
    assert "Staging operator" not in client.get("/me/").content.decode()


def test_outside_staging_operators_still_need_a_passkey(settings, client):
    settings.STAGING = False
    client.force_login(operator())
    assert client.get(reverse("operators:staging")).status_code == 403


def test_make_operator_only_on_staging(settings):
    user = User.objects.create_user("owner@example.org")
    settings.STAGING = False
    with pytest.raises(CommandError, match="only on staging"):
        call_command("make_operator", "--email", "owner@example.org", stdout=StringIO())
    settings.STAGING = True
    with pytest.raises(CommandError, match="no account"):
        call_command("make_operator", "--email", "nobody@example.org", stdout=StringIO())
    call_command("make_operator", "--email", "OWNER@example.org", stdout=StringIO())
    user.refresh_from_db()
    assert user.is_staff and user.is_superuser


def test_launch_check_fails_on_a_staging_site(settings):
    settings.STAGING = True
    line = launch.check_not_staging()
    assert line.status == launch.FAIL
    settings.STAGING = False
    assert launch.check_not_staging().status == launch.OK
