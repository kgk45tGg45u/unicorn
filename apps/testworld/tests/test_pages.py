"""P15.T13: the test world's pages, for the staging operator."""

import pytest
from django.urls import reverse

from apps.members.models import User
from apps.testworld.models import Person, Step, World

pytestmark = pytest.mark.django_db


@pytest.fixture
def operator(small_world, client):
    user = User.objects.create_user("op@example.org")
    user.is_staff = True
    user.save()
    client.force_login(user)
    return user


def test_the_button_runs_a_step_and_the_pages_show_it(operator, client):
    page = client.get(reverse("testworld:world"))
    assert page.status_code == 200 and "Run step 1" in page.content.decode()
    response = client.post(reverse("testworld:world"), {"action": "step"})
    assert response.status_code == 302 and response["Location"] == reverse("testworld:step", args=[1])
    step = client.get(response["Location"]).content.decode()
    assert "What happened" in step and "new people heard of Unicorn" in step
    assert "refused" in client.get(reverse("testworld:step", args=[1]), {"show": "refused"}).content.decode()
    people = client.get(reverse("testworld:people")).content.decode()
    assert Person.objects.filter(member__isnull=False).first().member.number in people
    assert "Run step 2" in client.get(reverse("testworld:world")).content.decode()
    assert Step.objects.get().started_by == f"staff-{operator.pk}"  # the operator has no member number


def test_the_operator_changes_the_worlds_settings(operator, client):
    data = {"action": "change", "target_size": "150", "lazy_share": "0,4", "service_share": "0.8"}
    data.update({f"share_{kind}": "0.2" for kind in ("worker", "buyer", "vanisher", "civic", "holder")})
    client.post(reverse("testworld:world"), data)
    world = World.get()
    assert world.target_size == 150 and str(world.lazy_share) == "0.40" and world.kind_shares["holder"] == 0.2
    data["lazy_share"] = "3"
    response = client.post(reverse("testworld:world"), data, follow=True)
    assert "between 0 and 1" in response.content.decode()


def test_the_pages_do_not_exist_outside_staging(operator, client, settings):
    settings.STAGING = False
    assert client.get(reverse("testworld:world")).status_code in (403, 404)


def test_the_mark_shows_on_a_fake_persons_profile_only_on_staging(operator, client, settings):
    from apps.testworld import engine

    engine.run_step()
    member = Person.objects.filter(member__isnull=False).first().member
    url = reverse("members:public_profile", args=[member.number])
    assert "test person" in client.get(url).content.decode()
    settings.STAGING = False
    assert "test person" not in client.get(url).content.decode()
