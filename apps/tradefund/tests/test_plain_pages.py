"""The pages about the shared euros in everyday words, with the main thing first (P15.T35)."""

import re
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.tradefund import payments, purchases
from apps.tradefund.models import BenefitClaim, GuaranteeClaim, Holder, PurchaseRequest

from .conftest import IBAN, make_holder, make_member, make_ticket

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture(autouse=True)
def just_logged_in(monkeypatch):
    """The extra check with a code has its own test (apps/members/tests/test_sensitive.py)."""
    monkeypatch.setattr("apps.core.decorators.checked_recently", lambda request: True)


def page(client, path, data=None):
    response = client.post(path, data, follow=True) if data is not None else client.get(path)
    assert response.status_code == 200, path
    return re.sub(r"\s+", " ", response.content.decode())


def request_to(payer, amount=40, **to):
    return payments.request_payment(
        payer=payer, amount=amount, currency="EUR", reason_kind="bill", ticket=make_ticket(), **to
    )


def test_becoming_a_euro_keeper_and_keeping_the_first_euros(client):
    ada = make_member("ada@x.org", "Ada")
    client.force_login(ada.user)
    assert "You keep no euros for all of us" in page(client, "/fund/me/")

    asked = page(client, "/fund/become-a-holder/", {"iban": IBAN, "currency": "EUR"})
    assert "Please read what you promise, and tick the box." in asked and IBAN in asked  # nothing has to be typed again
    assert not Holder.objects.exists()
    mine = page(client, "/fund/become-a-holder/", {"iban": IBAN, "currency": "EUR", "accept": "on"})
    assert "Thank you! You are a euro keeper now." in mine
    assert "The euros I keep" in mine and "They belong to all of us." in mine and "0 euros" in mine
    assert "Please pay" not in mine and "Did it arrive?" not in mine  # nothing waits, so nothing is asked


def test_somebody_who_was_a_euro_keeper_can_begin_again(client):
    ada = make_holder("ada@x.org", "Ada")
    client.force_login(ada.member.user)
    gone = page(client, "/fund/me/", {"do": "hand_over"})
    assert "You are no euro keeper any more." in gone and "Become a euro keeper again" in gone
    assert "Pass all euros on" not in gone and "The year " in gone  # the figures of the year stay
    page(client, "/fund/become-a-holder/", {"iban": IBAN, "currency": "EUR", "accept": "on"})
    ada.refresh_from_db()
    assert ada.status == "active"


def test_a_payment_asks_each_side_its_own_question(client):
    payer = make_holder("p@x.org", "Pia", amount=500)
    receiver = make_member("m@x.org", "Mo")
    pr = request_to(payer, payee_member=receiver)
    path = f"/fund/pay/{pr.pk}/"

    client.force_login(payer.member.user)
    asked = page(client, path)
    assert "Please pay 40 euros" in asked and "Mo (M-" in asked and pr.reference in asked
    assert "40 euros" in page(client, "/fund/me/") and "40 euros" in page(client, "/fund/pay/")
    client.force_login(receiver.user)
    asked = page(client, path)
    assert "Did 40 euros arrive?" in asked and "Account number" not in asked and "Please pay" not in asked
    assert "Thank you. It is written down." in page(client, path, {"do": "received", "amount": "40"})
    client.force_login(payer.member.user)  # the other side was faster: nobody is told to pay twice
    asked = page(client, path)
    assert "Did you send 40 euros?" in asked and "Please pay" not in asked
    done = page(client, path, {"do": "sent", "amount": "40"})
    assert "Did you send" not in done and "Done." in done


def test_points_are_counted_as_people_count(client):
    payer = make_holder("p@x.org", "Pia", amount=500)
    receiver = make_member("m@x.org", "Mo")
    pr = request_to(payer, payee_member=receiver)
    payments.confirm_received(pr, receiver, "40")
    payments.confirm_sent(pr, payer.member, "40")
    client.force_login(payer.member.user)
    points = page(client, "/fund/trust/")
    assert "You have 22 of 100 points." in points and "+20 points" in points and "+2 points" in points
    assert "It changes nothing about your work, your UNIQ, your votes or prices." in points  # HF-11, for everybody
    event = payer.trust_events.last()
    assert "Please write in a few words what is wrong." in page(
        client, f"/fund/trust/{event.pk}/contest/", {"why": "no"}
    )
    page(client, f"/fund/trust/{event.pk}/contest/", {"why": "I paid on time, my bank was slow."})
    assert "This is wrong" not in page(client, "/fund/trust/")  # somebody looks at it already


def test_asking_for_something_from_a_shop_says_what_is_missing(client):
    ada = make_member("ada@x.org", "Ada")
    make_holder("h@x.org", "Hal", amount=500)
    client.force_login(ada.user)
    asked = page(client, "/fund/purchase/new/", {"description": "", "est_price": "ten", "why": "to bake bread"})
    assert "Please write what you need." in asked and "to bake bread" in asked
    assert "Please write the price as a number, for example 12.50." in asked
    done = page(client, "/fund/purchase/new/", {"description": "50 kg of flour", "est_price": "45,50"})
    thing = PurchaseRequest.objects.get()
    assert (thing.est_price, thing.currency) == (D("45.50"), "EUR") and "about 45.50 euros" in done
    assert "50 kg of flour" in page(client, "/fund/purchase/")


def test_the_bill_is_added_when_a_euro_keeper_paid_the_shop(client):
    ada = make_member("ada@x.org", "Ada")
    payer = make_holder("h@x.org", "Hal", amount=500)
    client.force_login(ada.user)
    thing = purchases.create_purchase(ada, "Paper", "12.50", seller="Shop", seller_iban=IBAN)
    purchases.start_payment(thing)
    pr = payments.PaymentRequest.objects.get()
    payments.confirm_sent(pr, payer.member, "12.50")
    payments.confirm_received(pr, ada, "12.50")
    path = f"/fund/purchase/{thing.pk}/"
    asked = page(client, path)
    assert "Do you have the bill?" in asked and "How much did you pay?" not in asked and "Yes, it is there" in asked
    assert "Please add a photo of the bill." in page(client, path, {"do": "bought"})
    bill = SimpleUploadedFile("bill.pdf", b"%PDF-1.4 bill", content_type="application/pdf")
    assert "Do you have the bill?" not in page(client, path, {"do": "bought", "receipt": bill})
    thing.refresh_from_db()
    assert thing.receipt_id
    assert "Done." in page(client, path, {"do": "delivered"})


def test_help_with_my_bills_keeps_what_was_written(client):
    ada = make_member("ada@x.org", "Ada")
    client.force_login(ada.user)
    first = page(client, "/fund/benefits/")
    assert "Would you like to work less in your job outside Unicorn?" in first and "One more bill" in first
    wrong = page(client, "/fund/benefits/", {"kind1": "rent", "amount1": "", "payee1": "Landlord", "income": "900"})
    assert "Please write how much it is for one month." in wrong and "Landlord" in wrong and "900" in wrong
    assert not BenefitClaim.objects.exists()
    page(
        client,
        "/fund/benefits/",
        {"kind1": "rent", "amount1": "450,50", "kind2": "health_insurance", "amount2": "120", "income": "900"},
    )
    claim = BenefitClaim.objects.get()
    assert [b.amount_eur for b in claim.bills.order_by("pk")] == [D("450.50"), D("120.00")]
    assert claim.income_eur == D("900.00")


def test_too_little_for_what_i_need_is_told_for_a_month(client):
    ada = make_member("ada@x.org", "Ada")
    client.force_login(ada.user)
    first = page(client, "/fund/benefits/")
    month = re.search(r'<select[^>]*name="month">.*?<option value="(\d{4}-\d{2})">(\w+ \d{4})<', first)
    assert month  # a month is chosen by its name, nobody has to know how to write it
    after = page(
        client,
        "/fund/benefits/",
        {"do": "guarantee", "month": month[1], "shortfall": "80", "explanation": "The rent went up."},
    )
    assert GuaranteeClaim.objects.get().shortfall_eur == D("80.00") and f"80 euros were missing in {month[2]}" in after


def test_the_shared_euros_are_open_to_everybody_in_plain_words(client):
    make_holder("h@x.org", "Hal", amount=1234)
    text = page(client, "/fund/")
    assert "1234 euros" in text and "Hal" not in text and "Make a donation" in text
    for word in ("trade fund", "holder", "set aside", "Outgoings"):
        assert word not in text.split("<main", 1)[1].split("</main>", 1)[0], word
