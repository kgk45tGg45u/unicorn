"""“Offer my work”: one guided path of small steps (owner, 2026-12-25, P15.T33).

What is it, where will you do it, how do people get it, how long does it take, what do you need, look and publish.
The answers are kept in a `WorkDraft`, so a person can stop and go on another day. Nothing is opened, made or shown to
anybody before the last button, and that button works only for verified members (HF-13). Nobody types a price: it is
worked out from the answers (HF-3).
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import audit
from apps.core.notify import notify
from apps.members import services as member_services
from apps.units import finding
from apps.units import services as unit_services
from apps.units.models import Unit

from . import services, words
from .models import Item, Offer, OfferInput, UnitOfMeasure, WorkDraft
from .services import CatalogueError
from .words import plain

WHAT, WHERE, HOW, TIME, NEEDS, LOOK = STEPS = ("what", "where", "how", "time", "needs", "look")
MOST_NEEDS = 40


# --- The answers ---


def draft_of(member):
    return WorkDraft.objects.filter(member=member).first() if member is not None else None


def fresh(member, item=None, unit=None) -> WorkDraft:
    """A new draft, not kept before the first answer. `item`: "I can make this" on the page of what people look for.
    `unit`: from its own page."""
    answers = {}
    if item is not None:
        answers.update(kind=item.kind, name=item.name, item=item.pk)
    if unit is not None and unit_services.can_edit_unit(member, unit):
        answers["where"] = unit.pk
        if unit.kind == "social":
            answers["kind"] = "free"
    return WorkDraft(member=member, answers=answers, done=[])


def keep(draft, step, answers) -> WorkDraft:
    """Keep the answers of one step. Another kind of work, or another way to count it, asks the later steps again."""
    before = draft.answers
    after = {**before, **answers}
    done = [s for s in draft.done if s != step]
    if step == WHAT and draft.done and before.get("kind") != after["kind"]:
        done = []
        for name in ("where", "booking", "place", "uom"):
            after.pop(name, None)
    if step == HOW and HOW in draft.done and measure(before) != measure(after):
        done = [s for s in done if s != TIME]
    if step == WHAT and before.get("name") != after["name"]:
        after.pop("item", None)  # they gave it another name: it is something else now
        if before.get("unit_name") == own_name(draft.member, before):
            after["unit_name"] = own_name(draft.member, after)
    if is_job(before) != is_job(after):  # only a job has things that are needed once for each job
        after["needs"] = [{**n, "per_job": is_job(after)} for n in after.get("needs", [])]
    return _save(draft.member, after, [*done, step])


def _save(member, answers, done) -> WorkDraft:
    with transaction.atomic():
        kept, _created = WorkDraft.objects.update_or_create(member=member, defaults={"answers": answers, "done": done})
    return kept


def next_step(draft) -> str:
    """The first step that is not answered, or the last one: look and publish."""
    return next((s for s in STEPS[:-1] if s not in draft.done), LOOK)


def add_need(draft, row, index=None) -> WorkDraft:
    """Add a needed thing, or change the one at `index`."""
    needs = list(draft.answers.get("needs", []))
    if index is not None and 0 <= index < len(needs):
        needs[index] = row
    elif len(needs) >= MOST_NEEDS:
        raise CatalogueError(_("That are very many things. Please leave out the small ones."))
    else:
        needs.append(row)
    return _save(draft.member, {**draft.answers, "needs": needs}, draft.done)


def remove_need(draft, index) -> WorkDraft:
    needs = list(draft.answers.get("needs", []))
    if not 0 <= index < len(needs):
        return draft
    del needs[index]
    return _save(draft.member, {**draft.answers, "needs": needs}, draft.done)


def throw_away(member):
    with transaction.atomic():
        WorkDraft.objects.filter(member=member).delete()


def work_here(member, unit):
    """A workplace for several people was opened: the work that was being entered is done there, if it fits (T33)."""
    draft = draft_of(member)
    if draft is None or not draft.answers.get("name") or unit not in workplaces(member, draft.answers):
        return None
    return keep(draft, WHERE, {"where": unit.pk})


# --- What the answers mean ---


def is_job(answers) -> bool:
    """Paid by the hour: people ask for it, or choose a free time (P15.T22)."""
    return answers.get("kind") != "product" and answers.get("booking", "ask") in ("ask", "free_time")


def measure(answers) -> str:
    """What the price is for: one hour, one session, or one piece, kilogram, litre ..."""
    if answers.get("kind") == "product":
        return answers.get("uom") or "pc"
    return "h" if is_job(answers) else "service"


def measure_words(answers) -> str:
    """The word after "How many do you make?": pieces, kilograms ..."""
    return words.measure(UnitOfMeasure.objects.get(code=measure(answers)))


def offer_fields(answers) -> dict:
    """The offer's words and its cycle, as `create_offer` takes them."""
    description = (answers.get("description") or "").strip()
    if answers["kind"] == "product":
        fields = {
            "description": description,
            "batch_size": Decimal(answers["go"]),
            "direct_minutes_per_batch": answers["work"],
            "cycle_days": answers.get("days") or 0,
            "setup_minutes": answers.get("setup") or 0,
        }
        if answers.get("least_go"):
            fields["min_batch"] = Decimal(answers["least_go"])
        return fields
    place = answers["place"]
    travel = (answers.get("travel") or 0) if place == "customer" else 0
    fields = {"description": description, "place": place, "travel_minutes": travel}
    if is_job(answers):
        least, most = answers["least"], answers["most"]
        return {
            **fields,
            "booking_mode": answers["booking"],
            "duration_minutes": 60,
            "capacity": 1,
            "job_min_minutes": least,
            "job_max_minutes": most,
        }
    fields.update(booking_mode="sessions", duration_minutes=answers["duration"], capacity=answers["people"])
    if answers.get("a_week"):
        fields["max_per_week"] = answers["a_week"]
    return fields


def existing_item(answers):
    """The item others know already under this name and measure, or None."""
    return (
        Item.objects.filter(name__iexact=answers.get("name", ""), uom_id=measure(answers))
        .exclude(status="retired")
        .first()
    )


def made_here(name, uom=None) -> list:
    """The items of this name that somebody in Unicorn makes or does now."""
    found = Item.objects.filter(name__iexact=(name or "").strip(), offers__status="active").distinct()
    return list(found.filter(uom_id=uom) if uom else found)


def need_problem(row) -> str:
    """What is still missing in a needed thing, in a plain sentence. Empty: nothing."""
    if row["source"] == "unicorn" and not made_here(row["name"], row["uom"]):
        return _("Nobody in Unicorn makes this now. Do you have it, or does it have to be bought?")
    if row["source"] == "buy_outside" and not Decimal(row.get("price") or 0) > 0:
        return _("Please say what it costs in a shop, about.")
    if row.get("rhythm") and not Decimal(row.get("lasts_for") or 0) > 0:
        return _("Please say for how much work it is.")
    return ""


@dataclass
class Sketch:
    """The offer as it will be, before anything of it exists."""

    offer: Offer
    rows: list = field(default_factory=list)  # OfferInput rows that are not saved
    price: object = None
    problems: list = field(default_factory=list)


def _row(offer, need, item):
    return OfferInput(
        offer=offer,
        item=item,
        quantity_per_batch=Decimal(need["quantity"]),
        source=need["source"],
        rhythm=need.get("rhythm", ""),
        lasts_for=Decimal(need["lasts_for"]) if need.get("lasts_for") else None,
        euro_price_estimate=Decimal(need["price"]) if need.get("price") else None,
        per_job=bool(need.get("per_job")),
    )


def rows_of(answers) -> list:
    """The needed things as recipe rows that are not saved, to show how often each is needed."""
    kind = "product" if answers.get("kind") == "product" else "service"
    offer = Offer(
        item=Item(name=answers.get("name", ""), kind=kind, uom_id=measure(answers)),
        booking_mode=answers.get("booking", "ask") if kind == "service" else "sessions",
    )
    rows = []
    for need in answers.get("needs", []):
        items = made_here(need["name"], need["uom"]) if need["source"] == "unicorn" else []
        row = _row(offer, need, items[0] if items else Item(name=need["name"], uom_id=need["uom"]))
        row.made_here = bool(items)
        row.problem = need_problem(need)
        rows.append(row)
    return rows


def sketch(member, answers) -> Sketch:
    """The offer, its needed things and its price, worked out like the real ones but not saved."""
    rows = rows_of(answers)
    kind = "product" if answers["kind"] == "product" else "service"
    item = existing_item(answers) or Item(name=answers["name"], kind=kind, uom_id=measure(answers))
    offer = Offer(item=item, unit=workplace(member, answers) or Unit(name=answers.get("unit_name", "")))
    for key, value in offer_fields(answers).items():
        setattr(offer, key, value)
    for row in rows:
        row.offer = offer  # the finished one, so that "for each job" and its times are right
    counted = [r for r in rows if not r.problem]
    problems = [f"{r.item.name}: {r.problem}" for r in rows if r.problem]
    return Sketch(offer, rows, services.preview(offer, inputs=counted), problems)


# --- Where ---


def workplaces(member, answers) -> list:
    """The member's units where this work fits: free work only in one that is free for everyone, and the reverse."""
    free = answers.get("kind") == "free"
    mine = [u for u in unit_services.works_in(member) if (u.kind == "social") == free]
    return [u for u in mine if u.status in ("trial", "open", "paused") and unit_services.can_edit_unit(member, u)]


def workplace(member, answers):
    """The unit chosen for this work, or None for a new one."""
    chosen = answers.get("where")
    return next((u for u in workplaces(member, answers) if u.pk == chosen), None)


def own_name(member, answers) -> str:
    """A name for the workplace of somebody who works alone: "Anna's garden help"."""
    name = (answers.get("name") or "").strip()
    if name[1:2].islower():  # "Garden help", but not "IT help"
        name = name[:1].lower() + name[1:]
    who = member.display_name
    return (f"{who}' {name}" if who.endswith("s") else f"{who}'s {name}")[:80]


def reason_of(member, answers) -> dict:
    """The reason for another workplace that is plain from the answers, so that nobody has to give it (P15.T30)."""
    mine = unit_services.works_in(member)
    if not mine:
        return {}
    free = answers.get("kind") == "free"
    if free and all(u.kind != "social" for u in mine):
        return {"reason": "free"}
    if not free and all(u.kind == "social" for u in mine):
        return {"reason": "other", "reason_words": _("Where I work now, everything is free for everyone. This is not.")}
    return {}


def others(member, answers) -> list:
    """Workplaces that look for people for the same work, or make the same things nearby."""
    kind = "product" if answers.get("kind") == "product" else "service"
    return finding.suggest(member, answers.get("name", ""), kind, item=existing_item(answers))


def _open_workplace(member, answers, licence, insured):
    kind = {"product": "production", "free": "social"}.get(answers["kind"], "service")
    reason = reason_of(member, answers) or {k: answers.get(k, "") for k in ("reason", "reason_words")}
    return unit_services.open_unit(
        member,
        {
            "name": answers["unit_name"],
            "kind": kind,
            "mode": (answers.get("mode") if kind == "production" else "") or "on_order",
            "description": answers.get("description", ""),
            "town": answers.get("town", ""),
            "postcode": answers.get("postcode", ""),
            "country": member.country,
            "licence_kind_required": licence,
            "insurance_confirmed": bool(insured),
            **reason,
        },
    )


# --- The lists of the unions ---


def lists_for(answers) -> list:
    """What a union of workplaces wrote down for this item: a suggestion, never a price (docs/05 section 7)."""
    from apps.bodies.models import RecipeTemplate

    item = existing_item(answers)
    if item is None:
        return []
    return list(RecipeTemplate.objects.filter(item=item, union__status="active").select_related("union"))


def use_list(draft, template) -> WorkDraft:
    """Copy a union's list into the needed things. Every line can be changed or removed."""
    from apps.bodies.duties import template_needs

    size = Decimal(draft.answers.get("go") or 1) if draft.answers.get("kind") == "product" else Decimal(1)
    known = {n["name"].casefold() for n in draft.answers.get("needs", [])}
    for row in template_needs(template, size):
        if row["name"].casefold() not in known:
            draft = add_need(draft, {**row, "per_job": is_job(draft.answers)})
    return draft


# --- Changing an offer that exists (owner, 2026-12-25, P15.T36) ---


def answers_of(offer) -> dict:
    """The answers of the path as they would be for an offer that exists, to show them and to change them."""
    answers = {"name": offer.item.name, "description": offer.description or offer.item.description}
    if not offer.is_service:
        answers.update(
            kind="product",
            uom=offer.item.uom_id,
            keeps=offer.item.shelf_life_days,
            go=plain(offer.batch_size),
            work=offer.direct_minutes_per_batch,
            days=offer.cycle_days,
            setup=offer.setup_minutes or None,
        )
        if offer.min_batch and offer.min_batch != offer.batch_size:
            answers["least_go"] = plain(offer.min_batch)
        return answers
    answers.update(
        kind="free" if offer.unit.kind == "social" else "service",
        booking=offer.booking_mode,
        place=offer.place,
        travel=offer.travel_minutes or None,
    )
    if offer.is_job:
        answers.update(least=offer.job_min_minutes, most=offer.job_max_minutes or offer.job_min_minutes)
    else:
        answers.update(duration=offer.duration_minutes, people=offer.capacity, a_week=offer.max_per_week)
    return answers


def change(member, offer, answers) -> Offer:
    """Keep new answers about an offer that exists. Its name, and what it is counted in, belong to the item: they
    stay, because others offer and need the same item."""
    fields = offer_fields({**answers_of(offer), **answers})
    if offer.is_service:  # an answer that was taken away
        fields.setdefault("max_per_week", None)
    else:
        fields.setdefault("min_batch", fields["batch_size"])
    return services.update_offer(member, offer, **fields)


# --- The needed things of an offer that exists ---


def add_to(member, offer, need) -> OfferInput:
    """Write a needed thing into what an offer needs."""
    extra = {"per_job": bool(need.get("per_job"))}
    if need["source"] == "buy_outside":
        extra["euro_price_estimate"] = Decimal(need.get("price") or 0)
    if need["source"] == "own_free":
        extra["provided_by_id"] = need.get("provided_by") or member.pk
    return services.add_input(
        member,
        offer,
        need["name"],
        need["uom"],
        Decimal(need["quantity"]),
        need["source"],
        rhythm=need.get("rhythm", ""),
        lasts_for=need.get("lasts_for") or None,
        **extra,
    )


def need_of(row) -> dict:
    """A row of what an offer needs, as the answers of the form."""
    need = {
        "name": row.item.name,
        "source": row.source,
        "uom": row.item.uom_id,
        "quantity": plain(row.quantity_per_batch),
        "rhythm": row.rhythm,
        "per_job": row.per_job,
    }
    if row.lasts_for:
        need["lasts_for"] = plain(row.lasts_for)
    if row.euro_price_estimate:
        need["price"] = plain(row.euro_price_estimate)
    if row.provided_by_id:
        need["provided_by"] = row.provided_by_id
    return need


def change_row(member, row, need) -> OfferInput:
    """New answers about a thing an offer needs. If only the numbers are new, the row itself stays."""
    before, after = need_of(row), {"provided_by": member.pk, **need}
    same = [before["name"].casefold(), before["source"]] == [after["name"].casefold(), after["source"]]
    if same and row.source == "own_free":
        same = before.get("provided_by") == after["provided_by"]
        if same:
            return row
    elif same and all(before[k] == after[k] for k in ("uom", "rhythm", "per_job")):
        return services.update_input(
            member,
            row,
            quantity=after["quantity"],
            euro_price_estimate=after.get("price"),
            lasts_for=after.get("lasts_for"),
        )
    with transaction.atomic():
        services.remove_input(member, row)
        return add_to(member, row.offer, need)


# --- Publishing ---


def publish(member, licence="", insured=False) -> Offer:
    """Make everything at once: the workplace if there is none yet, the item, the offer with what it needs. If one
    part is refused, nothing is left half-made and the answers stay."""
    if not member_services.is_verified(member):  # HF-13
        raise CatalogueError(_("You can publish this as soon as you are a member. We keep it for you."))
    with transaction.atomic():
        draft = WorkDraft.objects.select_for_update().filter(member=member).first()
        if draft is None or next_step(draft) != LOOK:
            raise CatalogueError(_("Some questions are still open."))
        answers = draft.answers
        problems = [f"{r.item.name}: {r.problem}" for r in rows_of(answers) if r.problem]
        if problems:
            raise services.RecipeBlocked(problems)
        try:
            unit = workplace(member, answers) or _open_workplace(member, answers, licence, insured)
        except unit_services.UnitError as e:
            raise CatalogueError(str(e)) from None
        product = answers["kind"] == "product"
        item = services.item_for_offer(
            member,
            unit,
            answers["name"],
            "product" if product else "service",
            measure(answers) if product else "",
            shelf_life_days=answers.get("keeps") if product else None,
            per_hour=is_job(answers),
        )
        if Offer.objects.filter(unit=unit, item=item).exclude(status="retired").exists():
            raise CatalogueError(
                _("%(unit)s offers %(item)s already. You can change it there.") % {"unit": unit.name, "item": item.name}
            )
        offer = services.create_offer(member, unit, item, **offer_fields(answers))
        for need in answers.get("needs", []):
            add_to(member, offer, need)
        offer = services.publish_offer(offer, member)
        draft.delete()
        audit.record(member.number, "work.offered", offer, unit=unit.pk)
    return offer


def tell_verified(member):
    """Somebody who prepared their work is a member now: only the last button is left (HF-13)."""
    draft = draft_of(member)
    if draft is None or not draft.answers.get("name"):
        return
    ready = next_step(draft) == LOOK
    text = (
        _("You are a member now. Your offer “%(what)s” is ready: look at it once more, then press Publish.")
        if ready
        else _("You are a member now. Go on with your offer “%(what)s”: a few questions are still open.")
    )
    notify(member, text % {"what": draft.answers["name"]}, reverse("catalogue:offer_work"), email=True)


def register():
    if tell_verified not in member_services.VERIFIED_HOOKS:
        member_services.VERIFIED_HOOKS.append(tell_verified)
