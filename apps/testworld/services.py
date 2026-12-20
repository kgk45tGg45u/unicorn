"""What the operator can do with the test world (staging only)."""

from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count
from django.utils.translation import gettext as _

from apps.core import audit
from apps.operators import services as operators

from . import engine
from .models import Person, World

KINDS = [key for key, _label in Person.KINDS]


def run_step(user):
    operators.need_operator(user)
    try:
        return engine.run_step(started_by=operators.actor_ref(user))
    except engine.WorldError as e:
        raise operators.OperatorError(str(e)) from None


def _share(raw, name):
    try:
        value = Decimal(str(raw).strip().replace(",", "."))
    except InvalidOperation:
        raise operators.OperatorError(_("%(name)s: please enter a share between 0 and 1.") % {"name": name}) from None
    if not Decimal(0) <= value <= Decimal(1):
        raise operators.OperatorError(_("%(name)s: please enter a share between 0 and 1.") % {"name": name})
    return value


def change_world(user, target_size, lazy_share, service_share, kind_shares: dict):
    """The size the world grows to, the share of lazy people, of services, and of each kind of person."""
    operators.need_operator(user)
    try:
        size = int(str(target_size).strip())
    except ValueError:
        raise operators.OperatorError(_("Please enter the number of people as a whole number.")) from None
    if not 1 <= size <= 2000:
        raise operators.OperatorError(_("The test world can have between 1 and 2000 people."))
    shares = {kind: float(_share(kind_shares.get(kind, 0), kind)) for kind in KINDS}
    if sum(shares.values()) <= 0:
        raise operators.OperatorError(_("At least one kind of person needs a share above 0."))
    with transaction.atomic():
        world = World.objects.select_for_update().get_or_create(pk=1)[0]
        world.target_size = size
        world.lazy_share = _share(lazy_share, _("Lazy people"))
        world.service_share = _share(service_share, _("Services"))
        world.kind_shares = shares
        world.save()
        audit.record(operators.actor_ref(user), "testworld.changed", world, target_size=size)
    return world


def summary() -> dict:
    """Who is in the test world, by kind and by how far they got."""
    people = Person.objects.all()
    by_stage = dict(people.values_list("stage").annotate(n=Count("id")).order_by())
    gone = sum(1 for p in people.only("notes", "stage") if p.stage != "gave_up" and p.notes.get("gone"))
    return {
        "total": people.count(),
        "by_kind": dict(people.values_list("kind").annotate(n=Count("id")).order_by()),
        "by_stage": by_stage,
        "lazy": people.filter(lazy=True).count(),
        "twins": people.filter(twin_of__isnull=False).count(),
        "members": people.filter(member__status="member").count(),
        "gone": gone,
    }
