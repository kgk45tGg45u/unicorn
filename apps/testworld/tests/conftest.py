from io import StringIO

import pytest
from django.core.management import call_command

from apps.testworld.models import World


@pytest.fixture
def staging(settings, db):
    """A staging site with the defaults and contracts loaded, and verification off (the operator's default)."""
    settings.STAGING = True
    call_command("load_defaults", stdout=StringIO())
    call_command("loaddata", "contracts", verbosity=0)
    return settings


@pytest.fixture
def small_world(staging):
    """A world that stays small, so that the tests stay quick."""
    world = World.get()
    world.target_size = 24
    world.save()
    return world
