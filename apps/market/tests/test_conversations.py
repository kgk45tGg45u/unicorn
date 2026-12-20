"""'Ask the provider' and a contact on offers (owner, 2026-12-20, P15.T25)."""

import pytest
from django.urls import reverse

from apps.catalogue import services as cat
from apps.market import conversations
from apps.market.models import Conversation, Message
from apps.market.services import MarketError
from apps.members import services as members
from apps.privacy import export
from apps.tickets.models import Notification

from .conftest import make_member, unit_for

pytestmark = pytest.mark.django_db


def offer_of(provider):
    unit = unit_for(provider, "byte-help", kind="service")
    item = cat.create_item("Computer help", "service", "service")
    offer = cat.create_offer(provider, unit, item, duration_minutes=60, capacity=1)
    cat.publish_offer(offer, provider)
    return offer


def test_only_the_member_and_the_units_workers_read_a_conversation(client):
    provider, customer, stranger = make_member("p@x.org", "Pia"), make_member("c@x.org", "Cem"), make_member()
    offer = offer_of(provider)
    client.force_login(customer.user)
    r = client.post(reverse("market:ask_provider", args=[offer.pk]), {"text": "Can you come on Saturday?"})
    c = Conversation.objects.get()
    assert r.status_code == 302 and r["Location"] == reverse("market:conversation", args=[c.pk])
    assert Notification.objects.filter(member=provider, url=reverse("market:conversation", args=[c.pk])).exists()
    assert client.get(reverse("market:ask_provider", args=[offer.pk]))["Location"].endswith(f"/messages/{c.pk}/")

    client.force_login(provider.user)
    assert "Can you come on Saturday?" in client.get(reverse("market:conversation", args=[c.pk])).content.decode()
    client.post(reverse("market:conversation", args=[c.pk]), {"text": "Yes, at ten."})
    assert Notification.objects.filter(member=customer).exists()
    assert "Cem" in client.get(reverse("market:work", args=[offer.unit.slug])).content.decode()

    client.force_login(stranger.user)
    assert client.get(reverse("market:conversation", args=[c.pk])).status_code == 404
    client.post(reverse("market:conversation", args=[c.pk]), {"text": "spam"})
    assert Message.objects.count() == 2
    with pytest.raises(MarketError):
        conversations.send(provider, offer=offer, text="to myself")  # one's own unit
    with pytest.raises(MarketError):
        conversations.send(customer, offer=offer, text="   ")


def test_the_contact_is_shown_only_when_switched_on_and_only_to_members(client):
    provider, customer = make_member("p@x.org", "Pia"), make_member("c@x.org", "Cem")
    offer = offer_of(provider)
    page = reverse("catalogue:offer", args=[offer.pk])
    members.set_offer_contact(provider, "0170 1234567", show=False)
    client.force_login(customer.user)
    assert "0170 1234567" not in client.get(page).content.decode()
    client.force_login(provider.user)
    client.post(reverse("members:offer_contact"), {"contact": "0170 1234567", "show": "1"})
    provider.refresh_from_db()
    assert provider.show_offer_contact and members.get_private(provider)["offer_contact"] == "0170 1234567"
    client.force_login(customer.user)
    assert "0170 1234567" in client.get(page).content.decode()
    client.logout()
    assert "0170 1234567" not in client.get(page).content.decode()  # visitors without an account never see it


def test_the_export_has_the_messages_and_deletion_removes_their_text():
    provider, customer = make_member("p@x.org", "Pia"), make_member("c@x.org", "Cem")
    offer = offer_of(provider)
    conversations.send(customer, offer=offer, text="How many hours for a new laptop?")
    members.set_offer_contact(customer, "cem@example.org", show=True)
    data = export.build(customer)
    assert data["message"][0]["text"] == "How many hours for a new laptop?"
    assert data["private_data"][0]["offer_contact"] == "cem@example.org"
    members.delete_account(customer)
    customer.refresh_from_db()
    assert Message.objects.get().text == "" and not customer.show_offer_contact
