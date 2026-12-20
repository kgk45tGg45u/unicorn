"""P15.T12: the defaults changed directly on staging; every fund's balance for operators."""

from decimal import Decimal
from io import StringIO

import pytest
from allauth.mfa.models import Authenticator
from django.core.management import call_command
from django.urls import reverse

from apps.members.models import User
from apps.operators import services
from apps.rules.models import ParameterChange
from apps.rules.services import get_param
from apps.tradefund.tests.conftest import make_holder
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture(autouse=True)
def world(db):
    call_command("load_defaults", stdout=StringIO())
    call_command("loaddata", "contracts", verbosity=0)


def operator(email="op@example.org"):
    user = make_member(email, "Operator").user
    user.is_staff = True
    user.save()
    return user


def test_hf16_operator_settings_only_on_staging(settings):
    settings.STAGING = False
    with pytest.raises(services.OperatorError):
        services.change_setting(operator(), "governance.confirmers.min_member_months", "0", "test")
    assert get_param("governance.confirmers.min_member_months") == 3
    assert not ParameterChange.objects.exclude(decided_by="defaults-file").exists()


def test_a_change_names_the_operator_and_the_reason_and_the_bounds_still_hold(settings):
    settings.STAGING = True
    op = operator()
    services.change_setting(op, "governance.confirmers.min_member_months", " 0 ", "new people may be drawn")
    assert get_param("governance.confirmers.min_member_months") == 0
    change = ParameterChange.objects.exclude(decided_by="defaults-file").get()
    assert change.decided_by == f"staging operator {op.member.number}"
    assert change.reason == "Changed directly on staging: new people may be drawn"
    with pytest.raises(services.OperatorError, match="may not be higher"):
        services.change_setting(op, "governance.confirmers.min_member_months", "25", "too many")
    with pytest.raises(services.OperatorError, match="whole number"):
        services.change_setting(op, "governance.confirmers.min_member_months", "two", "words")
    with pytest.raises(services.OperatorError, match="why"):
        services.change_setting(op, "governance.confirmers.min_member_months", "1", " ")
    with pytest.raises(services.OperatorError, match="may not be lower"):  # a hard bound needs the hard frame
        services.change_setting(op, "membership.vouches_needed", "0", "no vouches")


def test_yes_no_decimals_and_lists(settings):
    settings.STAGING = True
    op = operator()
    services.change_setting(op, "membership.in_person_check", "false", "test")
    services.change_setting(op, "economy.flat_tax.start_rate", "0,25", "test")
    services.change_setting(op, "sectors.starter_services", "Repairs\n\nTeaching\n", "test")
    assert get_param("membership.in_person_check") is False
    assert get_param("economy.flat_tax.start_rate") == D("0.25")
    assert get_param("sectors.starter_services") == ["Repairs", "Teaching"]


def test_the_settings_page(settings, client):
    settings.STAGING = True
    client.force_login(operator())
    url = reverse("operators:settings")
    page = client.get(url, {"q": "confirmers"}).content.decode()
    assert "governance.confirmers.min_member_months" in page and "economy.flat_tax.method" not in page
    response = client.post(
        url, {"key": "governance.confirmers.deadline_hours", "value": "48", "reason": "faster tests", "q": "x"}
    )
    assert response.status_code == 302 and response["Location"].endswith("#governance.confirmers.deadline_hours")
    assert get_param("governance.confirmers.deadline_hours") == 48
    settings.STAGING = False
    assert client.get(url).status_code in (403, 404)


def test_the_balances_page_adds_up_the_books(settings, client):
    from apps.market.tests.conftest import fund

    settings.STAGING = False
    worker = make_member("w@example.org", "Worker")
    fund(worker, 10)
    make_holder("h@example.org", "Holder", amount=D("150.00"))
    user = operator()
    Authenticator.objects.create(user=user, type=Authenticator.Type.WEBAUTHN, data={"name": "key"})
    client.force_login(user)
    page = client.get(reverse("operators:balances")).content.decode()
    assert "-10.0000" in page  # Fund 2 paid out 10 UNIQ
    assert "150.00" in page and "Holder" in page and worker.number in page
    assert "Staging operator" not in page  # the staging links only on staging


def test_the_balances_page_is_only_for_operators(client):
    member = make_member("m@example.org", "Member")
    client.force_login(member.user)
    assert client.get(reverse("operators:balances")).status_code == 403
    client.logout()
    assert client.get(reverse("operators:balances")).status_code == 302  # to the login page
    assert not User.objects.filter(is_staff=True).exists()
