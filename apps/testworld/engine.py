"""One step of the test world: about 12 hours of life (P15.T13, owner's decision of 2026-12-20).

A step brings new people, then gives everyone who is active a turn: first what waits for them (a seat to answer, a
session to mark, an order to hand over), then what their kind of person does. Every action goes through the same
services as a person's clicks, in its own transaction. What the app refuses is written in the step's log in the
app's own words; an unexpected error is written there too, and the world goes on.

The real clock is not changed: a session booked for tomorrow can be marked performed only when tomorrow has come.
"""

import logging
import math
import random
import time
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from .models import Person, Step, World

logger = logging.getLogger(__name__)

STEP_SECONDS = 35  # a page may take at most 60 seconds (gunicorn and Apache); the jobs at the end get up to 10
STUCK_AFTER = timedelta(minutes=5)  # a step that was cut off by the server counts as finished after this
FIRST_GROUP = 10  # people who arrive in the first step
EXPECTED = (ValueError, ValidationError, PermissionDenied)  # the app's own "no", in plain words

# The settings the test world needs on staging, each with its reason (applied once, when the world starts).
WORLD_SETTINGS = [
    (
        "governance.confirmers.min_member_months",
        0,
        "The test world on staging: new people can be drawn as confirmers at once (there are no founders).",
    ),
]

BASE_ACTIVITY = {"worker": 0.8, "buyer": 0.45, "civic": 0.6, "holder": 0.6, "vanisher": 0.0}
MOOD_ACTIVITY = {"active": 1.0, "busy": 0.35, "away": 0.0}


class WorldError(ValueError):
    """The test world cannot do this now. The message is plain words."""


def _message(error) -> str:
    if isinstance(error, ValidationError):
        return " ".join(error.messages)
    return str(error) or type(error).__name__


@dataclass
class Ctx:
    world: World
    step: Step
    rng: random.Random
    seconds: float = STEP_SECONDS
    started: float = field(default_factory=lambda: time.monotonic())  # read when used (tests freeze the clock)

    def time_left(self) -> float:
        return self.seconds - (time.monotonic() - self.started)

    def record(self, person, action, result, text):
        counts = self.step.counts.setdefault(action, {"ok": 0, "refused": 0, "error": 0})
        counts[result] += 1
        self.step.log.append({"p": person.number if person else 0, "a": action, "r": result, "t": str(text)[:400]})

    def act(self, person, action, fn, ok=None, what=""):
        """Do one thing as `person`, in its own transaction. Returns what `fn` returned, or None if it failed.

        `ok` is the log line on success (a text, or a function of the result); `what` names the try on refusal."""
        try:
            with transaction.atomic():
                result = fn()
        except EXPECTED as e:
            self.record(
                person,
                action,
                "refused",
                _("%(who)s tried to %(what)s. The app said: %(why)s")
                % {"who": who(person), "what": what or action.replace("_", " "), "why": _message(e)},
            )
            return None
        except Exception as e:  # a bug or a database hiccup: written down, and the world goes on
            logger.warning("test world: %s failed with %s", action, type(e).__name__)
            self.record(person, action, "error", f"{who(person)}: {type(e).__name__}: {str(e)[:200]}")
            return None
        if ok is not None:
            self.record(person, action, "ok", ok(result) if callable(ok) else ok)
        return result


def who(person) -> str:
    member = person.member if person and person.member_id else None
    if member is not None:
        return member.display_name.strip() or member.number
    return _("Test person %(n)s") % {"n": person.number if person else 0}


def chance(ctx, p) -> bool:
    return ctx.rng.random() < p


def poisson(rng, lam) -> int:
    """How many arrive, on average `lam` (Knuth's method; small numbers only)."""
    limit, k, product = math.exp(-lam), 0, rng.random()
    while product > limit:
        k += 1
        product *= rng.random()
    return k


# --- People arrive ---


def _weighted(rng, shares: dict) -> str:
    total = sum(shares.values())
    pick, upto = rng.random() * total, 0.0
    for key, share in shares.items():
        upto += share
        if pick < upto:
            return key
    return next(iter(shares))


def new_person(ctx, number) -> Person:
    from . import trades

    rng, world = ctx.rng, ctx.world
    already = Person.objects.filter(lazy=True, stage="member", twin_of__isnull=True, twins__isnull=True)
    if number > 15 and rng.random() < 0.03 and already.exists():  # forgot they had an account, or wants a second
        original = rng.choice(list(already.order_by("number")[:300]))
        return Person.objects.create(
            number=number,
            kind="vanisher",
            lazy=True,
            arrived_step=ctx.step.number,
            twin_of=original,
            notes={"stops_at": "member"},
        )
    kind = _weighted(rng, world.kind_shares)
    lazy = rng.random() < float(world.lazy_share)
    offering = {"worker": 1.0, "buyer": 0.25, "civic": 0.2, "holder": 0.6, "vanisher": 0.0}[kind]
    offers, trade = "", ""
    if rng.random() < offering:
        offers = "service" if rng.random() < float(world.service_share) else "product"
        if kind == "holder" and rng.random() < 0.6:
            offers = "product"  # holders who make things can sell them outside
        trade = rng.choice(trades.SERVICES if offers == "service" else trades.PRODUCTS).key
    notes = {}
    if kind == "vanisher":
        notes["stops_at"] = rng.choice(["account", "account", "about", "member", "member"])
    return Person.objects.create(
        number=number, kind=kind, lazy=lazy, offers=offers, trade=trade, arrived_step=ctx.step.number, notes=notes
    )


def arrivals(ctx) -> int:
    count = Person.objects.count()
    room = ctx.world.target_size - count
    if room <= 0:
        return 0
    if count == 0:
        wanted = FIRST_GROUP
    else:
        joined = Person.objects.filter(stage="member").count()
        wanted = poisson(ctx.rng, min(8.0, 1.5 + 0.03 * joined))  # word of mouth: more people, more friends
    wanted = min(wanted, room)
    first = (Person.objects.aggregate(n=Max("number"))["n"] or 0) + 1
    for number in range(first, first + wanted):
        new_person(ctx, number)
    if wanted:
        text = ngettext(
            "%(n)s new person heard of Unicorn and will try to join.",
            "%(n)s new people heard of Unicorn and will try to join.",
            wanted,
        )
        ctx.record(None, "arrive", "ok", text % {"n": wanted})
    return wanted


# --- Moods and turns ---


def update_mood(ctx, person) -> bool:
    """Busy weeks, holidays, coming back. Returns True when the mood changed."""
    if ctx.step.number < person.mood_until:
        return False
    roll, before = ctx.rng.random(), person.mood
    if person.mood == "active":
        if roll < 0.05:
            person.mood, person.mood_until = "busy", ctx.step.number + ctx.rng.randint(2, 8)
        elif roll < 0.07:
            person.mood, person.mood_until = "away", ctx.step.number + ctx.rng.randint(4, 20)
    elif roll < (0.3 if person.mood == "busy" else 0.2):
        person.mood = "active"
    return person.mood != before


def gone(person) -> bool:
    return person.stage == "gave_up" or bool(person.notes.get("gone"))


def acts_now(ctx, person) -> bool:
    if gone(person):
        return False
    if person.stage != "member":  # still joining: careful people go on at once, lazy ones another day
        return chance(ctx, 0.5 if person.lazy else 0.9)
    p = BASE_ACTIVITY[person.kind] * MOOD_ACTIVITY[person.mood] * (0.7 if person.lazy else 1.0)
    return chance(ctx, p)


def turn(ctx, person):
    from . import joining

    if person.stage != "member" or not person.notes.get("portfolio"):
        joining.advance(ctx, person)
        if person.stage != "member":
            return
    member = person.member
    if member is None:
        return
    member.refresh_from_db(fields=["status"])
    if member.status != "member":  # waits to be verified, was suspended, or left
        return
    for behaviour in behaviours(person):
        if ctx.time_left() <= 0:
            return
        behaviour(ctx, person)


def behaviours(person) -> list:
    """What a member does in a turn: first what waits for them, then what their kind does."""
    from functools import partial

    from . import civic, euros, work

    shop = partial(
        work.shopping, appetite={"worker": 0.25, "buyer": 0.6, "civic": 0.3, "holder": 0.3}.get(person.kind, 0)
    )
    discuss = partial(civic.initiative, keen=1.0 if person.kind == "civic" else 0.15)
    by_kind = {
        "worker": [work.worker_initiative, shop, discuss],
        "buyer": [shop, work.worker_initiative, discuss],
        "civic": [discuss, shop, work.worker_initiative],
        "holder": [work.worker_initiative, shop, discuss],
    }
    money = []
    if person.kind == "holder" or (person.offers == "product" and person.number % 5 < 2):
        money.append(euros.holder_initiative)  # holders, and some makers who want to sell outside
    if person.offers == "product":
        money.append(euros.ask_the_fund)  # materials bought outside for the orders
    return [civic.duties, work.duties, euros.duties, *by_kind.get(person.kind, []), *money]


def world_actions(ctx):
    """What happens around the members: outside customers find the outside shop."""
    from . import euros

    euros.outside_customers(ctx)


# --- The step ---


def start_world(ctx):
    from apps.rules import services as rules
    from apps.rules.models import Parameter

    for key, value, reason in WORLD_SETTINGS:
        parameter = Parameter.objects.filter(key=key).first()
        if parameter is None or parameter.value == value:
            continue
        rules.set_param(key, value, decided_by="staging test world", decided_tier="hard", reason=reason)
        ctx.record(None, "world_setting", "ok", _("Setting %(key)s is now %(value)s: %(why)s") % {
            "key": key, "value": value, "why": reason})  # fmt: skip
    World.objects.filter(pk=ctx.world.pk).update(started_at=timezone.now())


def run_step(started_by="test", seconds=STEP_SECONDS) -> Step:
    """Run one step. Staging only; one step at a time."""
    from apps.core.jobs import run_due

    if not settings.STAGING:
        raise WorldError(_("The test world exists only on the staging site."))
    now = timezone.now()
    with transaction.atomic():
        world = World.objects.select_for_update().get_or_create(pk=1)[0]
        if world.running_since and now - world.running_since < STUCK_AFTER:
            raise WorldError(_("A step is running already. Please wait until it has finished."))
        world.running_since = now
        world.save(update_fields=["running_since"])
        number = world.steps_done + 1
        Step.objects.filter(number=number).delete()  # a step that was cut off by the server is done again
        step = Step.objects.create(number=number, started_by=str(started_by)[:32])
    ctx = Ctx(world=world, step=step, rng=random.Random(f"{world.seed}:step:{number}"), seconds=seconds)
    try:
        if world.started_at is None:
            start_world(ctx)
        arrivals(ctx)
        people = list(
            Person.objects.exclude(stage="gave_up").select_related("member", "user", "twin_of").order_by("number")
        )
        ctx.rng.shuffle(people)
        for person in people:
            if ctx.time_left() <= 0:
                step.cut_short = True
                break
            changed = update_mood(ctx, person)
            if acts_now(ctx, person):
                turn(ctx, person)
                changed = True
            if changed:
                person.save()
        if ctx.time_left() > 0:
            world_actions(ctx)
        run_due(max_seconds=max(2, min(10, ctx.time_left() + 5)))  # prices, notifications, deadlines
    finally:
        step.finished_at = timezone.now()
        step.save()
        World.objects.filter(pk=world.pk).update(running_since=None, steps_done=number)
    return step
