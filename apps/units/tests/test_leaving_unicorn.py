"""Only who really leaves Unicorn gives something up: looking at the pages about it changes nothing (P15.T39)."""

import importlib

import pytest
from django.apps import apps
from django.urls import reverse

from apps.bodies import services as unions
from apps.bodies.models import UnionDelegate
from apps.bodies.tests.conftest import council_unit, one_person_unit
from apps.members import services as ms
from apps.tradefund.models import Holder
from apps.units import services
from apps.units.models import Responsibility, UnitMembership

pytestmark = pytest.mark.django_db

give_back = importlib.import_module("apps.units.migrations.0016_give_back_workplaces").give_back


@pytest.fixture
def mira():
    """Works alone, speaks for the workplace in a union, and keeps euros for all (none at the moment)."""
    unit, member = one_person_unit("mira-sews", "mira@x.org")
    unions.form_union(member, unit, "Tailors", ["wood"])
    Holder.objects.create(member=member)
    return member


def everything(member):
    """What somebody gives up when they leave: their place, the turn as contact person, the union, the euros."""
    return (
        UnitMembership.objects.filter(member=member, left_at__isnull=True).count(),
        Responsibility.objects.filter(member=member, ends_at__isnull=True).count(),
        UnionDelegate.objects.filter(member=member, ends_at__isnull=True).count(),
        Holder.objects.filter(member=member, status=Holder.ACTIVE).count(),
    )


@pytest.mark.parametrize("name", ["members:leave", "members:delete"])
def test_looking_at_the_page_changes_nothing(client, monkeypatch, mira, name):
    monkeypatch.setattr("apps.core.decorators.checked_recently", lambda request: True)
    assert everything(mira) == (1, 1, 1, 1)
    client.force_login(mira.user)
    assert client.get(reverse(name)).status_code == 200
    assert client.post(reverse(name)).status_code == 200  # without the yes it is only looked at too
    assert everything(mira) == (1, 1, 1, 1)


def test_really_leaving_ends_all_of_it(mira):
    assert ms.leave_blockers(mira) == [] and everything(mira) == (1, 1, 1, 1)
    ms.leave(mira)
    assert everything(mira) == (0, 0, 0, 0)


def test_when_something_has_to_be_finished_first_nothing_is_given_up(monkeypatch, mira):
    monkeypatch.setattr(ms, "LEAVE_CHECKS", [*ms.LEAVE_CHECKS, lambda member: ["Please finish this first."]])
    with pytest.raises(ms.LeaveBlocked):
        ms.leave(mira)
    assert everything(mira) == (1, 1, 1, 1)


def lose(member):
    """What the two pages did before: everything ended, and nothing was written down about it."""
    for step in ms.LEAVE_STEPS:
        step(member)


def test_who_lost_a_workplace_by_looking_gets_it_back(mira):
    lose(mira)
    assert everything(mira)[:3] == (0, 0, 0)
    give_back(apps, None)
    assert everything(mira)[:3] == (1, 1, 1)
    assert services.is_worker(mira, mira.unit_memberships.get().unit)
    give_back(apps, None)  # a second time changes nothing
    assert everything(mira)[:3] == (1, 1, 1)


def test_a_turn_that_somebody_took_over_stays_with_them():
    unit, people = council_unit("bakery", ["a@x.org", "b@x.org", "c@x.org"])
    lose(people[0])
    assert services.responsible(unit).member == people[1]
    give_back(apps, None)
    assert services.is_worker(people[0], unit) and services.responsible(unit).member == people[1]


def test_who_wanted_to_go_is_not_brought_back(mira):
    unit, people = council_unit("bakery", ["a@x.org", "b@x.org", "c@x.org"])
    services.leave_unit(people[1], unit)
    ms.leave(mira)
    give_back(apps, None)
    assert not services.is_worker(people[1], unit) and everything(mira) == (0, 0, 0, 0)
