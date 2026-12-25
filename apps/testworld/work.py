"""How fake people work and buy (P15.T14): units, offers, sessions, bookings, products, hours and councils.

Everything goes through the market's, the catalogue's and the units' services. The clock is the real one: a session
can be marked performed only after it started, and a batch is done only when its days have passed.
"""

import hashlib
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal

from django.utils import timezone
from django.utils.translation import gettext as _

from . import people, texts, trades
from .engine import chance, who

D = Decimal


# --- Small helpers ---


def _local_now():
    from apps.ledger.services import BERLIN

    return timezone.now().astimezone(BERLIN)


def _today():
    return _local_now().date()


def _unit_ids(member) -> set:
    from apps.units.models import UnitMembership

    return set(UnitMembership.objects.filter(member=member, left_at__isnull=True).values_list("unit_id", flat=True))


def my_unit(person):
    """The unit the person works in for their trade, if it is still there."""
    from apps.units.models import Unit

    pk = person.notes.get("unit")
    if not pk:
        return None
    unit = Unit.objects.filter(pk=pk).first()
    if unit is None or unit.status in ("closed", "closing", "merged") or pk not in _unit_ids(person.member):
        person.notes.pop("unit", None)
        person.notes.pop("offer", None)
        return None
    return unit


def my_offer(person):
    from apps.catalogue.models import Offer

    pk = person.notes.get("offer")
    offer = Offer.objects.filter(pk=pk).select_related("item", "unit").first() if pk else None
    if offer is None or offer.status == "retired":
        person.notes.pop("offer", None)
        return None
    return offer


def available_uniq(member) -> Decimal:
    from apps.ledger import services as ledger

    try:
        return ledger.available(ledger.member_account(member))
    except ledger.LedgerError:
        return D(0)


def person_of(member_id):
    from .models import Person

    return Person.objects.filter(member_id=member_id).first()


def _unit_word(unit):
    return f"'{unit.name}'"


def _when(moment):
    from apps.ledger.services import BERLIN

    return moment.astimezone(BERLIN).strftime("%a %d %b %H:%M")


def really_done(ctx, booking, provider) -> bool:
    """Whether a session marked performed really took place. Lazy providers sometimes mark one that did not.

    Worked out from the booking, so that the provider and the customer agree without telling each other."""
    if provider is None or not provider.lazy:
        return True
    digest = hashlib.sha256(f"{ctx.world.seed}:done:{booking.pk}".encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF >= 0.15


# --- Turns ---


def duties(ctx, person):
    """What waits for this person as a provider, a maker, a customer or a council member."""
    perform_sessions(ctx, person)
    confirm_sessions(ctx, person)
    make_batches(ctx, person)
    look_at_things(ctx, person)
    confirm_received(ctx, person)
    council(ctx, person)


def worker_initiative(ctx, person):
    """A person who offers something: a unit, an offer, sessions or batches, and now and then their own hours."""
    if not person.trade:
        return
    unit = my_unit(person)
    if unit is None:
        find_a_unit(ctx, person)
        return
    if unit.status not in ("trial", "open"):
        return  # waits for random confirmers, or paused
    offer = my_offer(person)
    if offer is None:
        make_offer(ctx, person, unit)
        return
    if offer.status == "draft":
        publish(ctx, person, offer)
        return
    if offer.status != "active":
        return
    if offer.is_service:
        keep_sessions_open(ctx, person, offer)
    else:
        make_ahead(ctx, person, offer)
    look_for_people(ctx, person, unit, offer)
    other_hours(ctx, person, unit)


def shopping(ctx, person, appetite):
    """Book a service or order a product, if the person feels like it (and, if careful, can pay for it)."""
    if not chance(ctx, appetite):
        return
    cancel_something(ctx, person)
    if chance(ctx, 0.75):
        book_a_session(ctx, person)
    else:
        order_a_product(ctx, person)


# --- Units ---


def find_a_unit(ctx, person):
    """Ask to join someone's unit of the same trade, or open one's own."""
    from apps.units import finding
    from apps.units import services as units
    from apps.units.models import JoinRequest, Unit

    member = person.member
    asked = person.notes.get("asked_unit")
    if asked:
        request = JoinRequest.objects.filter(unit_id=asked, member=member).order_by("-pk").first()
        if request is not None and request.status == "accepted":
            person.notes["unit"] = asked
            person.notes.pop("asked_unit")
            sign_rules(ctx, person, Unit.objects.get(pk=asked))
            return
        if request is not None and request.status == "open" and person.notes.get("asked_turns", 0) < 6:
            person.notes["asked_turns"] = person.notes.get("asked_turns", 0) + 1
            return
        person.notes.pop("asked_unit")  # declined, or nobody answered: open one's own
    elif chance(ctx, 0.25):
        from .models import Person

        same = [
            p.notes.get("unit")
            for p in Person.objects.filter(trade=person.trade).exclude(pk=person.pk)
            if p.notes.get("unit")
        ]
        candidates = list(Unit.objects.filter(pk__in=same, status__in=("trial", "open")))
        trade = trades.BY_KEY[person.trade]
        looking = [s for s in finding.suggest(member, trade.item, trade.kind) if s.posting is not None]
        if looking or candidates:
            posting = looking[0].posting if looking else None  # a unit that looks for people comes first
            unit = posting.unit if posting else ctx.rng.choice(candidates)
            words = texts.say(texts.JOIN_MESSAGES, ctx.rng, person.lazy)
            request = ctx.act(
                person,
                "join_unit",
                lambda: units.request_to_join(unit, member, words, posting=posting),
                ok=_("%(who)s asked to work in %(unit)s.") % {"who": who(person), "unit": _unit_word(unit)},
                what=_("join a unit"),
            )
            if request is not None:
                person.notes["asked_unit"] = unit.pk
                if request.status == "accepted":
                    person.notes["unit"] = unit.pk
                    person.notes.pop("asked_unit")
            return
    open_unit(ctx, person)


def open_unit(ctx, person):
    from apps.units import services as units
    from apps.units.forms import OpenUnitForm

    trade = trades.BY_KEY[person.trade]
    rng = ctx.rng
    me = people.identity(ctx.world.seed, person.twin_of.number if person.twin_of_id else person.number)
    name = trade.unit_name.format(first=me.first)
    data = {
        "name": name.lower() if person.lazy and rng.random() < 0.4 else name,
        "kind": trade.unit_kind,
        "mode": "continuous" if trade.kind == "service" else "on_order",
        "description": trade.description,
        "town": me.town,
        "postcode": me.postcode,
        "country": me.country,
        "licence_kind_required": "",
        # Insurance is optional (owner, 2026-12-20): most service people say they are insured, some do not.
        "insurance_confirmed": "on" if trade.unit_kind != "production" and rng.random() < 0.7 else "",
    }
    if person.lazy:
        tries = person.notes.get("unit_tries", 0)
        if rng.random() < 0.5:
            data["description"] = rng.choice(["", trade.item.lower(), "ask me"])
        if rng.random() < 0.3:
            data["postcode"], data["town"] = people.lazy_postcode(me, rng), rng.choice(["", me.town.lower()])
        person.notes["unit_tries"] = tries + 1
    second = bool(units.works_in(person.member))
    if second and not person.lazy:  # lazy people forget to say why, and the app asks again
        data["reason"] = rng.choice(["town", "not_there"])
    form = OpenUnitForm(data, second=second)
    if not form.is_valid():
        errors = "; ".join(f"{k}: {' '.join(v)}" for k, v in form.errors.items())
        ctx.record(person, "open_unit", "refused", _("%(who)s: the unit form said: %(why)s") % {
            "who": who(person), "why": errors})  # fmt: skip
        return
    unit = ctx.act(
        person,
        "open_unit",
        lambda: units.open_unit(person.member, form.cleaned_data),
        ok=lambda u: (
            _("%(who)s opened the unit %(unit)s (%(status)s).")
            % {"who": who(person), "unit": _unit_word(u), "status": u.get_status_display()}
        ),
        what=_("open a unit"),
    )
    if unit is not None:
        person.notes["unit"] = unit.pk


def look_for_people(ctx, person, unit, offer):
    """A small unit now and then looks for one more person for the work it offers."""
    from apps.units import finding
    from apps.units import services as units

    if not chance(ctx, 0.02) or units.workers(unit).count() > 3 or not units.can_edit_unit(person.member, unit):
        return
    if unit.people_wanted.filter(status="open").exists():
        return
    ctx.act(
        person,
        "look_for_people",
        lambda: finding.post(
            person.member, unit, offer.item.name, people=1, hours_per_week=ctx.rng.choice([5, 10, 20]), item=offer.item
        ),
        ok=_("%(who)s looks for somebody to work at %(unit)s.") % {"who": who(person), "unit": _unit_word(unit)},
        what=_("look for people"),
    )


def sign_rules(ctx, person, unit):
    """Careful workers sign the council rules of a unit they join."""
    from apps.units import council_rules

    if person.lazy and chance(ctx, 0.6):
        return
    ctx.act(
        person,
        "sign_rules",
        lambda: council_rules.sign_current(person.member, unit),
        ok=_("%(who)s signed the council rules of %(unit)s.") % {"who": who(person), "unit": _unit_word(unit)},
        what=_("sign the council rules"),
    )


# --- Offers ---


def _item_for(ctx, person, trade, unit):
    from apps.catalogue import services as catalogue
    from apps.catalogue.models import Item

    uom = "service" if trade.kind == "service" else trade.uom
    name = trade.item
    if person.lazy and trade.typo and chance(ctx, 0.3):
        name = trade.typo  # does not look for the item first, and types its name wrongly
    item = Item.objects.filter(name__iexact=name, uom_id=uom).exclude(status="retired").first()
    if item is not None:
        return item
    extra = {"shelf_life_days": trade.shelf_life} if trade.kind == "product" and trade.shelf_life else {}
    return catalogue.create_item(name, trade.kind, uom, unit=unit, **extra)


def make_offer(ctx, person, unit):
    from apps.catalogue import services as catalogue

    trade = trades.BY_KEY[person.trade]
    member, rng = person.member, ctx.rng

    def create():
        item = _item_for(ctx, person, trade, unit)
        if trade.kind == "service":
            fields = {
                "duration_minutes": trade.duration,
                "capacity": trade.capacity,
                "travel_minutes": trade.travel,
                "place": trade.place,
            }
        else:
            minutes = trade.minutes_per_batch
            if person.lazy and rng.random() < 0.3:
                minutes = rng.choice([minutes * 3, max(10, minutes // 4)])  # a wild guess of the working time
            fields = {
                "batch_size": D(trade.batch),
                "cycle_days": trade.cycle_days,
                "setup_minutes": trade.setup,
                "direct_minutes_per_batch": minutes,
            }
        offer = catalogue.create_offer(member, unit, item, **fields)
        for name, uom, quantity, euros, *often in trade.inputs:
            rhythm, lasts_for = often or ("", None)
            if lasts_for and person.lazy:
                lasts_for = rng.choice([lasts_for * 4, max(1, lasts_for // 4)])  # a guess the real use will correct
            catalogue.add_input(
                member,
                offer,
                name,
                uom,
                D(str(quantity)),
                "buy_outside",
                rhythm=rhythm,
                lasts_for=lasts_for,
                euro_price_estimate=D(str(euros)),
            )
        return offer

    offer = ctx.act(
        person,
        "make_offer",
        create,
        ok=lambda o: (
            _("%(who)s described the offer '%(item)s' of %(unit)s.")
            % {"who": who(person), "item": o.item.name, "unit": _unit_word(unit)}
        ),
        what=_("describe an offer"),
    )
    if offer is not None:
        person.notes["offer"] = offer.pk
        if not person.lazy or chance(ctx, 0.5):
            publish(ctx, person, offer)


def publish(ctx, person, offer):
    from apps.catalogue import services as catalogue

    def go():
        try:
            return catalogue.publish_offer(offer, person.member)
        except catalogue.RecipeBlocked as e:
            raise catalogue.CatalogueError(" ".join(e.messages)) from None

    ctx.act(
        person,
        "publish_offer",
        go,
        ok=lambda o: (
            (
                _("%(who)s published '%(item)s'.")
                if o.status == "active"
                else _("%(who)s asked to publish '%(item)s'; random confirmers decide first.")
            )
            % {"who": who(person), "item": o.item.name}
        ),
        what=_("publish an offer"),
    )


# --- Services: sessions and bookings ---


def keep_sessions_open(ctx, person, offer):
    """A provider keeps a few sessions open in the coming days."""
    from apps.market import services as market
    from apps.market.models import ServiceSlot

    member, rng = person.member, ctx.rng
    now = timezone.now()
    mine = ServiceSlot.objects.filter(provider=member, status__in=("open", "full"), starts_at__gt=now)
    wanted = rng.randint(1, 3) if person.lazy else rng.randint(2, 5)
    for _i in range(max(0, wanted - mine.count())):
        local = _local_now() + timedelta(days=rng.randint(1, 6))
        start = local.replace(hour=rng.randint(9, 18), minute=rng.choice([0, 30]), second=0, microsecond=0)
        end = start + timedelta(minutes=offer.duration_minutes or 60)
        if ServiceSlot.objects.filter(
            provider=member, status__in=("open", "full"), starts_at__lt=end, ends_at__gt=start
        ).exists():
            continue  # careful people look at their calendar first
        ctx.act(
            person,
            "offer_session",
            lambda start=start: market.create_slot(member, offer, start),
            ok=lambda s: (
                _("%(who)s offers '%(item)s' on %(when)s.")
                % {"who": who(person), "item": offer.item.name, "when": _when(s.starts_at)}
            ),
            what=_("offer a session"),
        )


def perform_sessions(ctx, person):
    """After a session's time: the provider marks it performed, or marks a customer who did not come."""
    from apps.market import services as market
    from apps.market.models import ServiceSlot

    member = person.member
    due = ServiceSlot.objects.filter(
        provider=member, status__in=("open", "full"), starts_at__lte=timezone.now(), bookings__status="booked"
    ).distinct()
    for slot in due.select_related("offer__item")[:6]:
        if person.lazy and chance(ctx, 0.4):
            continue  # another day
        for booking in slot.bookings.filter(status="booked").select_related("customer"):
            customer = person_of(booking.customer_id)
            if customer is not None and customer.lazy and chance(ctx, 0.2):
                ctx.act(
                    person,
                    "no_show",
                    lambda booking=booking: market.mark_no_show(booking, member),
                    ok=_("%(who)s noted that %(customer)s did not come to '%(item)s'.")
                    % {"who": who(person), "customer": booking.customer.display_name, "item": slot.offer.item.name},
                    what=_("mark a customer who did not come"),
                )
        ctx.act(
            person,
            "perform_session",
            lambda slot=slot: market.mark_performed(slot, member),
            ok=_("%(who)s marked '%(item)s' of %(when)s as performed.")
            % {"who": who(person), "item": slot.offer.item.name, "when": _when(slot.starts_at)},
            what=_("mark a session as performed"),
        )


def confirm_sessions(ctx, person):
    """The customer confirms a performed session, or disputes one that did not take place."""
    from apps.market import services as market
    from apps.market.models import Booking

    member = person.member
    for booking in Booking.objects.filter(customer=member, status="performed").select_related(
        "slot__offer__item", "slot__offer__unit"
    )[:6]:
        item = booking.slot.offer.item.name
        if really_done(ctx, booking, person_of(booking.slot.provider_id)):
            if person.lazy and chance(ctx, 0.6):
                continue  # forgets; the app confirms it by itself after a while
            done = ctx.act(
                person,
                "confirm_session",
                lambda booking=booking: market.confirm_performed(booking, member),
                ok=_("%(who)s confirmed '%(item)s'.") % {"who": who(person), "item": item},
                what=_("confirm a session"),
            )
            if done is not None and chance(ctx, 0.25):
                review(ctx, person, booking=done)
        elif not person.lazy or chance(ctx, 0.5):
            ctx.act(
                person,
                "dispute_session",
                lambda booking=booking: market.dispute_booking(
                    booking, member, texts.say(texts.DISPUTES, ctx.rng, person.lazy)
                ),
                ok=_("%(who)s says '%(item)s' did not take place.") % {"who": who(person), "item": item},
                what=_("dispute a session"),
            )


def review(ctx, person, booking=None, line=None):
    from apps.market import services as market

    good = chance(ctx, 0.85)
    stars = ctx.rng.choice([4, 5, 5]) if good else ctx.rng.choice([2, 3])
    text = texts.say(texts.REVIEWS_GOOD if good else texts.REVIEWS_BAD, ctx.rng, person.lazy)
    ctx.act(
        person,
        "review",
        lambda: market.write_review(person.member, booking=booking, order_line=line, stars=stars, text=text),
        ok=_("%(who)s wrote a review (%(stars)s stars).") % {"who": who(person), "stars": stars},
        what=_("write a review"),
    )


def book_a_session(ctx, person):
    from apps.market import services as market

    member = person.member
    mine = _unit_ids(member)
    offers = [
        o
        for o in market.search_offers(member, kind="service")
        if o.values_computed_at and o.unit_id not in mine and o.unit.kind != "coordination"
    ]
    if not offers:
        return
    offer = ctx.rng.choice(offers[:12])
    slots = [s for s in market.open_slots(offer, weeks=2) if s.provider_id != member.pk]
    if not slots:
        return
    free = offer.unit.kind == "social" or offer.value_total <= 0
    if not free and available_uniq(member) < offer.value_total and not (person.lazy and chance(ctx, 0.5)):
        return  # a careful person looks at their UNIQ first
    slot = ctx.rng.choice(slots[:5])
    ctx.act(
        person,
        "book_session",
        lambda: market.book(member, slot),
        ok=_("%(who)s booked '%(item)s' with %(unit)s for %(when)s (%(price)s UNIQ).")
        % {
            "who": who(person),
            "item": offer.item.name,
            "unit": _unit_word(offer.unit),
            "when": _when(slot.starts_at),
            "price": "0" if free else offer.value_total,
        },
        what=_("book '%(item)s'") % {"item": offer.item.name},
    )


def cancel_something(ctx, person):
    """Lazy people cancel bookings and orders now and then."""
    from apps.market import services as market
    from apps.market.models import Booking, OrderLine

    if not person.lazy or not chance(ctx, 0.08):
        return
    member = person.member
    booking = Booking.objects.filter(customer=member, status="booked", slot__starts_at__gt=timezone.now()).first()
    if booking is not None:
        ctx.act(
            person,
            "cancel_booking",
            lambda: market.cancel_booking(booking, member),
            ok=_("%(who)s cancelled a booking.") % {"who": who(person)},
            what=_("cancel a booking"),
        )
        return
    line = OrderLine.objects.filter(order__buyer=member, status__in=("placed", "in_production")).first()
    if line is not None:
        ctx.act(
            person,
            "cancel_order",
            lambda: market.cancel_line(line, member),
            ok=_("%(who)s cancelled an order.") % {"who": who(person)},
            what=_("cancel an order"),
        )


# --- Products ---


def order_a_product(ctx, person):
    from apps.market import services as market

    member = person.member
    mine = _unit_ids(member)
    offers = [o for o in market.search_offers(member, kind="product") if o.values_computed_at and o.unit_id not in mine]
    if not offers:
        return
    offer = ctx.rng.choice(offers[:12])
    quantity = D(ctx.rng.choice([1, 1, 1, 2, 3]))
    if available_uniq(member) < offer.value_total * quantity and not (person.lazy and chance(ctx, 0.5)):
        return
    ctx.act(
        person,
        "order_product",
        lambda: market.place_order(member, offer, quantity),
        ok=lambda line: (
            _("%(who)s ordered %(qty)s '%(item)s' from %(unit)s (%(total)s UNIQ).")
            % {
                "who": who(person),
                "qty": quantity,
                "item": offer.item.name,
                "unit": _unit_word(offer.unit),
                "total": line.total_uniq,
            }
        ),
        what=_("order '%(item)s'") % {"item": offer.item.name},
    )


def make_batches(ctx, person):
    """A maker starts open batches, finishes the ones whose days have passed, records the hours, hands over."""
    from apps.market import services as market
    from apps.market.models import OrderLine, ProductionOrder

    member = person.member
    units = _unit_ids(member)
    if not units:
        return
    now = timezone.now()
    for po in ProductionOrder.objects.filter(offer__unit_id__in=units, status__in=("open", "started")).select_related(
        "offer__item", "offer__unit"
    )[:4]:
        if person.lazy and chance(ctx, 0.4):
            continue
        item = po.offer.item.name
        if po.status == "open":
            ctx.act(
                person,
                "start_batch",
                lambda po=po: market.start_production(po, member),
                ok=_("%(who)s started a batch of %(qty)s '%(item)s'.")
                % {"who": who(person), "qty": format(po.quantity.normalize(), "f"), "item": item},
                what=_("start a batch"),
            )
        elif po.started_at and now - po.started_at >= timedelta(days=max(1, po.offer.cycle_days)) - timedelta(hours=2):
            made = po.quantity
            if person.lazy and chance(ctx, 0.2):
                made = (po.quantity * D("0.8")).to_integral_value()
            done = ctx.act(
                person,
                "finish_batch",
                lambda po=po, made=made: market.complete_production(po, member, made),
                ok=_("%(who)s finished %(qty)s '%(item)s'.")
                % {"who": who(person), "qty": format(made.normalize(), "f"), "item": item},
                what=_("finish a batch"),
            )
            if done is not None:
                batch_hours(ctx, person, done)
    for line in OrderLine.objects.filter(
        offer__unit_id__in=units, status__in=(OrderLine.READY, OrderLine.FROM_STOCK), order__buyer__isnull=False
    ).select_related("offer__item", "order__buyer")[:6]:
        shipment = getattr(line, "shipment", None)
        if shipment is not None and shipment.mode != "pickup":
            continue
        ctx.act(
            person,
            "hand_over",
            lambda line=line: market.hand_over(line, member),
            ok=_("%(who)s handed over %(qty)s '%(item)s' to %(buyer)s.")
            % {
                "who": who(person),
                "qty": format(line.quantity.normalize(), "f"),
                "item": line.offer.item.name,
                "buyer": line.order.buyer.display_name,
            },
            what=_("hand over an order"),
        )


def batch_hours(ctx, person, po):
    """The hours of a finished batch: careful people record about what it took, lazy ones forget or guess."""
    from apps.market import services as market

    offer, rng = po.offer, ctx.rng
    batches = po.quantity / (offer.batch_size or 1)
    minutes = int(offer.setup_minutes + (offer.direct_minutes_per_batch or 60) * batches)
    day = _today()
    if person.lazy:
        roll = rng.random()
        if roll < 0.35:
            return  # forgot
        if roll < 0.55:
            minutes *= 2
        elif roll < 0.75:
            day -= timedelta(days=rng.randint(2, 9))  # recorded late, on the wrong day
    else:
        minutes = int(minutes * rng.uniform(0.9, 1.1))
    minutes = max(1, min(minutes, 1440))
    ctx.act(
        person,
        "record_hours",
        lambda: market.record_production_hours(person.member, po, day, minutes),
        ok=_("%(who)s recorded %(h)s h %(m)s min for a batch of '%(item)s' on %(day)s.")
        % {"who": who(person), "h": minutes // 60, "m": minutes % 60, "item": offer.item.name, "day": day},
        what=_("record hours"),
    )


def look_at_things(ctx, person):
    """A worker says when a thing that lasts is finished or broken, and answers when the real work was different."""
    from apps.market import supplies
    from apps.units import services as units
    from apps.units.models import Unit

    member = person.member
    for unit in Unit.objects.filter(pk__in=_unit_ids(member), things_in_use__isnull=False).distinct():
        for thing in supplies.in_use(unit):
            enough = D(ctx.rng.choice(["1.0", "0.7", "1.4"]))
            if not thing.arrived or thing.rhythm != "lasting" or thing.used_share < enough:
                continue
            ctx.act(
                person,
                "thing_finished",
                lambda thing=thing: supplies.finish(member, thing),
                ok=_("%(who)s says that '%(item)s' of %(unit)s is finished after about %(done)s of %(work)s.")
                % {
                    "who": who(person),
                    "item": thing.item.name,
                    "unit": _unit_word(unit),
                    "done": thing.done,
                    "work": thing.expected_words,
                },
                what=_("say that a thing is finished"),
            )
        if not units.can_edit_unit(member, unit):
            continue
        for thing in supplies.questions(unit):
            take = not person.lazy
            ctx.act(
                person,
                "thing_answer",
                lambda thing=thing, take=take: supplies.answer_real(member, thing, take=take),
                ok=(
                    _("%(who)s took the real number for '%(item)s' into the price.")
                    if take
                    else _("%(who)s kept the expected number for '%(item)s'.")
                )
                % {"who": who(person), "item": thing.item.name},
                what=_("answer a question about real work"),
            )


def make_ahead(ctx, person, offer):
    """Makers make a little ahead of orders, up to the advance share of what they expect to sell."""
    from apps.market import services as market
    from apps.market.models import ProductionOrder

    if ProductionOrder.objects.filter(offer=offer, status__in=("open", "started")).exists() or not chance(ctx, 0.3):
        return
    estimate = person.notes.setdefault("expects_a_month", ctx.rng.randint(10, 60))
    left = market.allowed_advance(offer, estimate)
    quantity = min(left, offer.batch_size or left).quantize(D(1), rounding=ROUND_DOWN)  # never more than allowed
    if quantity <= 0:
        return
    ctx.act(
        person,
        "make_ahead",
        lambda: market.start_advance(offer, quantity, person.member, estimate),
        ok=_("%(who)s makes %(qty)s '%(item)s' ahead of orders.")
        % {"who": who(person), "qty": format(quantity.normalize(), "f"), "item": offer.item.name},
        what=_("make products ahead"),
    )


def confirm_received(ctx, person):
    from apps.market import services as market
    from apps.market.models import OrderLine

    member = person.member
    for line in OrderLine.objects.filter(order__buyer=member, status=OrderLine.HANDED_OVER).select_related(
        "offer__item"
    )[:6]:
        if person.lazy and chance(ctx, 0.6):
            continue
        done = ctx.act(
            person,
            "confirm_received",
            lambda line=line: market.confirm_received(line, member),
            ok=_("%(who)s confirmed receiving '%(item)s'.") % {"who": who(person), "item": line.offer.item.name},
            what=_("confirm an order"),
        )
        if done is not None and chance(ctx, 0.2):
            review(ctx, person, line=done)


# --- Hours outside batches and sessions ---


def other_hours(ctx, person, unit):
    """Hours typed in by hand: allowed only in social units and plan projects (owner, 2026-12-20, P15.T21).

    Careful people type them in only there, now and then; lazy ones sometimes try elsewhere and are refused.
    """
    from apps.units import services as units

    rng = ctx.rng
    if not chance(ctx, 0.25 if person.lazy else 0.12):
        return
    try:
        units.hand_rule(unit)
    except units.UnitError:
        if not (person.lazy and rng.random() < 0.3):
            return  # careful people know where their hours come from
    day, minutes = _today(), rng.randint(30, 120)
    if person.lazy:
        roll = rng.random()
        if roll < 0.25:
            minutes = rng.randint(660, 960)  # far too many for one day
        elif roll < 0.4:
            day += timedelta(days=1)  # a day that has not happened yet: the app refuses it
        elif roll < 0.6:
            day -= timedelta(days=rng.randint(3, 20))  # weeks late; maybe a closed month
    note = rng.choice([_("preparation"), _("a visit"), _("paperwork"), _("a class"), ""])
    ctx.act(
        person,
        "record_hours",
        lambda: units.record_hours_by_hand(person.member, unit, day, minutes, note=note),
        ok=lambda e: (
            _("%(who)s recorded %(h)s h %(m)s min of %(what)s at %(unit)s for %(day)s (%(status)s).")
            % {
                "who": who(person),
                "h": minutes // 60,
                "m": minutes % 60,
                "what": e.get_activity_display(),
                "unit": _unit_word(unit),
                "day": day,
                "status": e.get_status_display(),
            }
        ),
        what=_("record hours"),
    )


# --- Councils ---


def council(ctx, person):
    """A council member approves or rejects others' hours, decides join requests and votes on decisions."""
    from apps.units import services as units
    from apps.units.models import CouncilDecision, HoursEntry, JoinRequest, Unit

    member = person.member
    for unit in Unit.objects.filter(pk__in=_unit_ids(member)).exclude(kind="coordination"):
        if units.can_decide_joins(member, unit):
            for request in JoinRequest.objects.filter(unit=unit, status="open").select_related("member")[:3]:
                accept = chance(ctx, 0.85)
                ctx.act(
                    person,
                    "decide_join",
                    lambda request=request, accept=accept: units.decide_join(request, member, accept),
                    ok=(
                        _("%(who)s let %(other)s join %(unit)s.")
                        if accept
                        else _("%(who)s declined %(other)s at %(unit)s.")
                    )
                    % {"who": who(person), "other": request.member.display_name, "unit": _unit_word(unit)},
                    what=_("decide a join request"),
                )
        if not units.is_council_member(member, unit) or not units.has_council(unit):
            continue
        waiting = (
            HoursEntry.objects.filter(unit=unit, status="submitted")
            .exclude(member=member)
            .exclude(approvals__approver=member)
            .select_related("member")[:6]
        )
        for entry in waiting:
            judge_hours(ctx, person, entry)
        for decision in CouncilDecision.objects.filter(unit=unit, status="open").exclude(votes__member=member)[:3]:
            choice = ctx.rng.choice(["yes"] * 8 + ["no", "abstain"])
            ctx.act(
                person,
                "council_vote",
                lambda decision=decision, choice=choice: units.vote(decision, member, choice),
                ok=_("%(who)s voted %(choice)s on '%(title)s' in %(unit)s.")
                % {"who": who(person), "choice": choice, "title": decision.title, "unit": _unit_word(unit)},
                what=_("vote in the council"),
            )


def judge_hours(ctx, person, entry):
    """Careful council members reject what cannot be true; lazy ones sometimes let it through."""
    from apps.units import services as units

    member = person.member
    absurd = entry.minutes > 600
    hours = f"{entry.minutes // 60} h {entry.minutes % 60} min"
    if person.lazy and chance(ctx, 0.5):
        absurd = False  # does not look closely
    if absurd:
        reason = _("More than 10 hours in one day is not plausible. Please record what you really worked.")
        ctx.act(
            person,
            "reject_hours",
            lambda: units.reject_hours(entry, member, reason),
            ok=_("%(who)s rejected %(hours)s of %(other)s.")
            % {"who": who(person), "hours": hours, "other": entry.member.display_name},
            what=_("reject hours"),
        )
        return
    reason = _("Agreed in the council: a busy week.") if entry.needs_extra_approval else ""
    ctx.act(
        person,
        "approve_hours",
        lambda: units.approve_hours(entry, member, reason),
        ok=_("%(who)s approved %(hours)s of %(other)s.")
        % {"who": who(person), "hours": hours, "other": entry.member.display_name},
        what=_("approve hours"),
    )
