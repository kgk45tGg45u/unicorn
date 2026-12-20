"""P15.T16: fake people handle euros: outside sales, set-asides, purchases, payment requests."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.market.models import PurchaseNeed
from apps.market.tests.conftest import fund
from apps.testworld import civic, engine, euros, work
from apps.testworld.models import Step
from apps.testworld.tests.test_work import Sure, person, ready
from apps.tradefund import books
from apps.tradefund.models import FundEntry, PaymentRequest, PurchaseRequest

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def ctx(small_world):
    ctx = engine.Ctx(world=small_world, step=Step.objects.create(number=1, started_by="test"), rng=Sure())
    engine.start_world(ctx)
    return ctx


def test_an_outside_sale_brings_a_set_aside_into_the_trade_fund(ctx, client):
    maker = person(1, "holder", "jam")
    ready(ctx, maker)
    euros.holder_initiative(ctx, maker)  # signs the holder agreement
    euros.holder_initiative(ctx, maker)  # signs the outside seller terms and puts the jam in the shop
    assert work.my_offer(maker).sold_outside
    euros.outside_customers(ctx)  # someone outside orders
    euros.outside_orders(ctx, maker)  # the seller confirms the payment
    setaside = FundEntry.objects.get(kind="setaside")
    assert setaside.amount > 0 and books.fund_total_eur() >= setaside.amount  # (plus the holder's own donation)
    assert ctx.step.total("error") == 0, ctx.step.log
    maker.member.user.is_staff = True
    maker.member.user.save()
    client.force_login(maker.member.user)
    page = client.get(reverse("operators:balances")).content.decode()
    assert str(setaside.amount) in page


def test_a_unit_asks_the_fund_to_buy_its_materials_and_the_payment_is_confirmed(ctx):
    maker, buyer = person(1, "worker", "bread"), person(2, "buyer")
    holder = person(3, "holder")
    others = [person(n, "civic") for n in range(4, 9)]
    fund(buyer.member, 10)
    ready(ctx, maker)
    euros.become_holder(ctx, holder)
    books.post_fund(holder.member.holder, "setaside", D("200.00"), "test funding", "gift")
    work.order_a_product(ctx, buyer)  # the bread needs flour and salt bought outside
    assert PurchaseNeed.objects.filter(status="open").exists()
    euros.ask_the_fund(ctx, maker)
    purchase = PurchaseRequest.objects.get()
    for p in others:  # if the plan check is not green, random confirmers decide
        civic.answer_seats(ctx, p)
    purchase.refresh_from_db()
    assert purchase.status in ("paying", "approved", "bought"), purchase.status
    for _turn in range(2):
        for p in (holder, maker):
            euros.confirm_payments(ctx, p)
    assert PaymentRequest.objects.filter(status="confirmed").exists()
    purchase.refresh_from_db()
    if purchase.status == "bought":
        euros.purchases(ctx, maker)
        purchase.refresh_from_db()
        assert purchase.status == "closed"
    assert ctx.step.total("error") == 0, ctx.step.log


def test_made_up_account_numbers_are_plainly_not_real():
    iban = euros.fake_iban(42)
    assert iban.startswith("DE00TEST") and len(iban) == 22
    assert euros.quantity_text(D("200.0000")) == "200" and euros.quantity_text(D("0.2500")) == "0.25"
