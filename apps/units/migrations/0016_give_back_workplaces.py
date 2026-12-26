"""Gives back what members lost by only opening "Leave Unicorn" or "Delete my account" (P15.T39).

Before this release, these two pages took a member out of every workplace as soon as somebody looked at them. A place
that ended this way has no "unit.worker_left" in the records: whoever really stops working somewhere leaves that word.
"""

from datetime import timedelta

from django.db import migrations

NEAR = timedelta(minutes=5)  # the record is written in the same moment as the end of the place


def give_back(apps, schema_editor):
    AuditEvent = apps.get_model("core", "AuditEvent")
    UnitMembership = apps.get_model("units", "UnitMembership")
    Responsibility = apps.get_model("units", "Responsibility")
    UnionMembership = apps.get_model("bodies", "UnionMembership")
    UnionDelegate = apps.get_model("bodies", "UnionDelegate")

    ended = UnitMembership.objects.filter(left_at__isnull=False, member__status="member", member__left_at__isnull=True)
    for place in ended.select_related("member").order_by("-left_at"):
        unit, member = place.unit_id, place.member_id
        if UnitMembership.objects.filter(unit_id=unit, member_id=member, left_at__isnull=True).exists():
            continue  # they are back already
        if AuditEvent.objects.filter(
            verb="unit.worker_left",
            actor_ref=place.member.number,
            object_id=str(unit),
            created_at__range=(place.left_at - NEAR, place.left_at + NEAR),
        ).exists():
            continue  # they wanted to go
        UnitMembership.objects.filter(pk=place.pk).update(left_at=None, active_key=member)

        # The turn as contact person, when nobody took it over.
        turns = Responsibility.objects.filter(unit_id=unit)
        last = turns.order_by("-ends_at").first()
        if last is not None and last.member_id == member and not turns.filter(ends_at__isnull=True).exists():
            turns.filter(pk=last.pk).update(ends_at=None)

        # The turn to speak for the workplace in its unions, when nobody took it over.
        for union in UnionMembership.objects.filter(unit_id=unit, left_at__isnull=True).values_list("union", flat=True):
            turns = UnionDelegate.objects.filter(unit_id=unit, union_id=union)
            last = turns.order_by("-ends_at").first()
            if last is not None and last.member_id == member and not turns.filter(ends_at__isnull=True).exists():
                turns.filter(pk=last.pk).update(ends_at=None)


class Migration(migrations.Migration):
    dependencies = [
        ("units", "0015_licence_words"),
        ("bodies", "0007_plain_words"),
        ("core", "0004_restoretest"),
        ("members", "0015_plain_words"),
    ]
    operations = [migrations.RunPython(give_back, migrations.RunPython.noop)]
