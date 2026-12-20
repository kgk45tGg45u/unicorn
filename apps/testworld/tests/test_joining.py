"""P15.T13: the test world's people join through the same forms and services as everyone."""

import pytest
from django.core import mail
from django.core.mail import EmailMessage

from apps.core.mail import SkipInvalidAddresses, undeliverable
from apps.members.models import Member, MemberHash
from apps.testworld import engine, people
from apps.testworld.models import Person, Step

pytestmark = pytest.mark.django_db


def test_nothing_runs_outside_staging(settings, db):
    settings.STAGING = False
    with pytest.raises(engine.WorldError, match="only on the staging site"):
        engine.run_step()
    assert not Person.objects.exists() and not Step.objects.exists()


def test_the_first_step_brings_ten_people_who_join_and_become_members(small_world):
    step = engine.run_step()
    assert step.number == 1 and Person.objects.count() == engine.FIRST_GROUP
    assert step.total("error") == 0, [line for line in step.log if line["r"] == "error"]
    members = Member.objects.filter(test_person__isnull=False)
    assert members.exists()
    assert all(m.status == Member.MEMBER for m in members.filter(joined_at__isnull=False))  # verification is off
    assert all(p.user.email.endswith("@test-person.invalid") for p in Person.objects.exclude(user=None))
    small_world.refresh_from_db()
    assert small_world.steps_done == 1 and small_world.running_since is None and small_world.started_at


def test_a_few_steps_run_without_errors_and_the_world_stops_growing_at_its_size(small_world):
    for _i in range(6):
        step = engine.run_step()
        assert step.total("error") == 0, [line for line in step.log if line["r"] == "error"]
    assert Person.objects.count() <= small_world.target_size
    assert Person.objects.filter(stage="member").exists()


def test_the_world_sets_what_it_needs_once(small_world):
    from apps.rules.services import get_param

    engine.run_step()
    assert get_param("governance.confirmers.min_member_months") == 0


def test_a_lazy_persons_bad_form_input_is_refused_and_logged(small_world):
    person = Person.objects.create(number=1, kind="buyer", lazy=True, arrived_step=1, notes={})
    ctx = engine.Ctx(world=small_world, step=Step.objects.create(number=1, started_by="test"), rng=_Rigged())
    from apps.testworld import joining

    joining.sign_up(ctx, person)
    person.notes["about_tries"] = 0
    joining.about_you(ctx, person)
    refused = [line for line in ctx.step.log if line["r"] == "refused"]
    assert refused and "The form said" in refused[0]["t"]
    assert person.member is None


class _Rigged:
    """A random source that makes every mistake (always the first choice, always 'yes')."""

    def random(self):
        return 0.0

    def choice(self, seq):
        return seq[0]

    def randint(self, a, b):
        return a

    def randrange(self, a, b=None):
        return a if b is not None else 0


def test_a_second_sign_up_of_the_same_person_is_found(small_world):
    from apps.testworld import joining

    step = Step.objects.create(number=1, started_by="test")
    ctx = engine.Ctx(world=small_world, step=step, rng=__import__("random").Random(5))
    first = Person.objects.create(number=1, kind="buyer", arrived_step=1, notes={"stops_at": "none"})
    while first.stage != "member":
        joining.advance(ctx, first)
    # (the engine makes twins lazy; here the twin types carefully, so that no form refusal gets in the way)
    twin = Person.objects.create(number=2, kind="vanisher", arrived_step=1, twin_of=first, notes={})
    while twin.stage in ("new", "account"):
        joining.advance(ctx, twin)
    assert twin.member is not None and twin.user.email != first.user.email
    shared = set(MemberHash.objects.filter(member=first.member).values_list("value", flat=True))
    assert shared & set(MemberHash.objects.filter(member=twin.member).values_list("value", flat=True))
    from apps.core.models import AuditEvent

    assert AuditEvent.objects.filter(verb="duplicate_suspected").exists()


def test_the_same_seed_brings_the_same_people(small_world):
    assert people.identity("unicorn", 7) == people.identity("unicorn", 7)
    assert people.identity("unicorn", 7) != people.identity("other", 7)
    assert all(people.identity("unicorn", n).birth_date.year <= 2006 for n in range(1, 200))  # adults only


def test_no_mail_goes_to_an_invalid_address(settings):
    settings.UNICORN_EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    assert undeliverable("anna.x.1@test-person.invalid") and undeliverable("deleted-M-1@invalid")
    assert not undeliverable("someone@example.org")
    backend = SkipInvalidAddresses()
    fake = EmailMessage("Unicorn", "hello", None, ["anna.x.1@test-person.invalid"])
    real = EmailMessage("Unicorn", "hello", None, ["someone@example.org", "b.y.2@test-person.invalid"])
    assert backend.send_messages([fake, real]) == 1
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["someone@example.org"]
