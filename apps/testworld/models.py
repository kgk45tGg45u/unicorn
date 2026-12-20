"""The test world: fake people who live in staging (owner's decision of 2026-12-20, docs/11).

These tables only say who is fake and how the world goes on. Everything the fake people do is stored where
everyone's actions are stored, through the same services, so the rest of the app cannot tell them apart.
"""

from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _


def default_kind_shares():
    return {"worker": 0.35, "buyer": 0.20, "vanisher": 0.25, "civic": 0.15, "holder": 0.05}


class World(models.Model):
    """The test world's settings and progress. A single row."""

    seed = models.CharField(max_length=32, default="unicorn")
    started_at = models.DateTimeField(null=True, blank=True)
    target_size = models.PositiveIntegerField(default=400)
    lazy_share = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.30"))
    service_share = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.90"))
    kind_shares = models.JSONField(default=default_kind_shares)
    steps_done = models.PositiveIntegerField(default=0)
    running_since = models.DateTimeField(null=True, blank=True)  # a step is running (against double clicks)

    def __str__(self):
        return f"test world, {self.steps_done} steps"

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


class Person(models.Model):
    """One fake person. Their account, member, units and everything else are ordinary rows."""

    KINDS = [
        ("worker", _("works and offers something")),
        ("buyer", _("mostly buys")),
        ("vanisher", _("signs up and vanishes")),
        ("civic", _("takes part in tickets")),
        ("holder", _("holds euros for the group")),
    ]
    STAGES = [
        ("new", _("not signed up yet")),
        ("account", _("has an account")),
        ("about", _("told about themselves")),
        ("member", _("signed the contract")),
        ("gave_up", _("gave up joining")),
    ]
    MOODS = [("active", _("active")), ("busy", _("busy")), ("away", _("away"))]
    OFFERS = [("", _("nothing")), ("service", _("a service")), ("product", _("a product"))]

    number = models.PositiveIntegerField(unique=True)  # 1, 2, 3 … in the order they arrived
    kind = models.CharField(max_length=10, choices=KINDS)
    lazy = models.BooleanField(default=False)
    offers = models.CharField(max_length=8, choices=OFFERS, blank=True)
    trade = models.CharField(max_length=40, blank=True)  # a key of testworld.trades
    stage = models.CharField(max_length=8, choices=STAGES, default="new")
    mood = models.CharField(max_length=8, choices=MOODS, default="active")
    mood_until = models.PositiveIntegerField(default=0)  # the step at which the mood may change
    arrived_step = models.PositiveIntegerField()
    twin_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="twins")
    user = models.OneToOneField("members.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    member = models.OneToOneField(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="test_person"
    )
    notes = models.JSONField(default=dict, blank=True)  # what the person remembers: their unit, their offer, tries
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["number"]

    def __str__(self):
        return f"test person {self.number} ({self.kind}{', lazy' if self.lazy else ''})"


class Step(models.Model):
    """One press of the button: what about 12 hours of life brought."""

    number = models.PositiveIntegerField(unique=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    started_by = models.CharField(max_length=32)  # a member number, "command" or "test"
    counts = models.JSONField(default=dict)  # action -> {"ok": n, "refused": n, "error": n}
    log = models.JSONField(default=list)  # [{"p": person number, "a": action, "r": result, "t": text}]
    cut_short = models.BooleanField(default=False)  # stopped early to stay within the time a page may take

    class Meta:
        ordering = ["-number"]

    def __str__(self):
        return f"step {self.number}"

    def total(self, result):
        return sum(c.get(result, 0) for c in self.counts.values())
