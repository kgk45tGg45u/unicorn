"""P15.T14: fake people work, sell and buy through the market's services, with the real (here: frozen) clock."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.catalogue import services as catalogue
from apps.ledger import services as ledger
from apps.market.models import Booking, OrderLine
from apps.market.tests.conftest import fund
from apps.testworld import engine, work
from apps.testworld.models import Person, Step
from apps.units import services as units
from apps.units.models import HoursEntry
from apps.units.tests.conftest import make_member

pytestmark = pytest.mark.django_db
D = Decimal


class Sure:
    """A random source that always says yes and always takes the first choice."""

    def random(self):
        return 0.0

    def choice(self, seq):
        return seq[0]

    def randint(self, a, b):
        return a

    def uniform(self, a, b):
        return 1.0

    def randrange(self, a, b=None):
        return a if b is not None else 0


def person(number, kind, trade="", email=None):
    member = make_member(email or f"p{number}@example.org", f"Person {number}")
    member.joined_at = timezone.now() - timedelta(days=1)  # signed the contract (who may be drawn counts from it)
    member.save(update_fields=["joined_at"])
    return Person.objects.create(
        number=number,
        kind=kind,
        trade=trade,
        offers="service" if trade in ("haircut", "bike_repair") else ("product" if trade else ""),
        stage="member",
        member=member,
        user=member.user,
        arrived_step=1,
        notes={"portfolio": "done"},
    )


@pytest.fixture
def ctx(small_world):
    return engine.Ctx(world=small_world, step=Step.objects.create(number=1, started_by="test"), rng=Sure())


def ready(ctx, p):
    """The worker opens a unit, describes and publishes an offer; then the prices are computed."""
    for _turn in range(3):
        work.worker_initiative(ctx, p)
    catalogue.recompute_values()
    return work.my_offer(p)


def test_a_session_is_offered_booked_performed_confirmed_and_paid(ctx):
    provider, customer = person(1, "worker", "haircut"), person(2, "buyer")
    fund(customer.member, 10)
    offer = ready(ctx, provider)
    assert offer.status == "active" and offer.unit.status == "trial"
    work.keep_sessions_open(ctx, provider, offer)
    work.book_a_session(ctx, customer)
    booking = Booking.objects.get(customer=customer.member)
    with freeze_time(booking.slot.starts_at + timedelta(hours=2)):
        work.perform_sessions(ctx, provider)
        work.confirm_sessions(ctx, customer)
    booking.refresh_from_db()
    assert booking.status == "confirmed"
    entry = HoursEntry.objects.get(member=provider.member, activity="booking")
    assert entry.status == "paid"
    assert ledger.balance(ledger.member_account(provider.member)) > 0
    assert ctx.step.total("error") == 0, ctx.step.log


def test_a_product_is_ordered_made_handed_over_and_received(ctx):
    maker, buyer = person(1, "worker", "bread"), person(2, "buyer")
    fund(buyer.member, 10)
    offer = ready(ctx, maker)
    work.order_a_product(ctx, buyer)
    line = OrderLine.objects.get(order__buyer=buyer.member)
    work.make_batches(ctx, maker)  # starts the batch
    with freeze_time(timezone.now() + timedelta(days=offer.cycle_days, hours=1)):
        work.make_batches(ctx, maker)  # finishes it, records the hours and hands the bread over
        work.confirm_received(ctx, buyer)
    line.refresh_from_db()
    assert line.status == OrderLine.DELIVERED
    assert HoursEntry.objects.filter(member=maker.member, activity="order", status="paid").exists()
    assert ledger.balance(ledger.fund1()) == line.total_uniq
    assert ctx.step.total("error") == 0, ctx.step.log


def test_a_council_rejects_hours_that_cannot_be_true(ctx):
    first, second = person(1, "worker", "bike_repair"), person(2, "worker", "bike_repair")
    work.worker_initiative(ctx, first)  # opens the bike workshop
    unit = work.my_unit(first)
    request = units.request_to_join(unit, second.member)
    units.decide_join(request, first.member, True)
    assert units.has_council(unit)
    entry = units.record_hours(second.member, unit, timezone.localdate(), 900, activity="other")
    assert entry.status == "submitted"  # a council must approve it (HF-20)
    work.council(ctx, first)
    entry.refresh_from_db()
    assert entry.status == "rejected" and "not plausible" in entry.rejection_reason


def test_steps_with_the_clock_moving_run_without_errors(small_world):
    start = timezone.now()
    for i in range(8):
        with freeze_time(start + timedelta(hours=12 * i)):
            step = engine.run_step()
        assert step.total("error") == 0, [line for line in step.log if line["r"] == "error"]


def test_a_thing_that_lasts_is_bought_once_used_and_finished(ctx):
    from apps.market import supplies
    from apps.market.models import InputRequest, PurchaseNeed

    gardener, customer = person(1, "worker", "gardening"), person(2, "buyer")
    fund(customer.member, 60)
    offer = ready(ctx, gardener)
    row = offer.inputs.get(item__name="Garden gloves")
    assert (row.rhythm, row.lasts_for) == ("lasting", 12)
    work.keep_sessions_open(ctx, gardener, offer)
    work.book_a_session(ctx, customer)
    [gloves] = supplies.in_use(offer.unit)
    assert InputRequest.objects.count() == 1 and not gloves.arrived
    PurchaseNeed.objects.update(status="covered")
    supplies.count_use(offer, timezone.localdate(), session=15)
    work.look_at_things(ctx, gardener)
    row.refresh_from_db()
    assert row.lasts_for == 15 and ctx.step.total("error") == 0, ctx.step.log
    [new] = supplies.in_use(offer.unit)  # the booked session needs new gloves
    assert new != gloves


def test_a_unit_that_looks_for_people_is_found_by_somebody_of_the_same_trade(ctx):
    from apps.units.models import PeopleWanted

    first, second = person(1, "worker", "bike_repair"), person(2, "worker", "bike_repair")
    offer = ready(ctx, first)
    work.look_for_people(ctx, first, offer.unit, offer)
    posting = PeopleWanted.objects.get()
    work.find_a_unit(ctx, second)
    request = offer.unit.join_requests.get(member=second.member)
    assert request.posting == posting and second.notes["asked_unit"] == offer.unit_id
    work.council(ctx, first)
    posting.refresh_from_db()
    assert posting.status == "found" and units.is_worker(second.member, offer.unit)
    assert ctx.step.total("error") == 0, ctx.step.log
