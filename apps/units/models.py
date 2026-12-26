from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.members.models import Licence


def default_cover_radius():
    """The live default radius; falls back to 10 km before the defaults are loaded."""
    from apps.rules.services import get_param

    try:
        return get_param("logistics.default_cover_radius_km")
    except KeyError:
        return Decimal("10")


class Unit(models.Model):
    KINDS = [
        ("production", _("makes things")),
        ("service", _("helps people")),
        ("social", _("helps for free")),
        ("courier", _("brings things to people")),
        ("coordination", _("deciding together")),
    ]
    MODES = [
        ("continuous", _("all the time")),
        ("on_order", _("when somebody orders")),
        ("seasonal", _("in some months of the year")),
        ("project", _("once, until it is finished")),
    ]
    STATUSES = [
        ("trial", _("new")),
        ("open", _("open")),
        ("paused", _("stopped for now")),
        ("dormant", _("quiet for a long time")),
        ("closing", _("closes soon")),
        ("closed", _("closed")),
        ("merged", _("joined with another one")),
    ]

    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80, unique=True)
    kind = models.CharField(max_length=16, choices=KINDS)
    mode = models.CharField(max_length=12, choices=MODES, default="continuous")
    status = models.CharField(max_length=10, choices=STATUSES, default="trial")
    status_note = models.CharField(max_length=120, blank=True)
    trade_code = models.CharField(max_length=16, blank=True)
    description = models.TextField(blank=True)

    town = models.CharField(max_length=80, blank=True)
    postcode = models.CharField(max_length=12, blank=True)
    country = models.CharField(max_length=2, blank=True)
    lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    cover_radius_km = models.DecimalField(max_digits=7, decimal_places=2, default=default_cover_radius)
    cover_postcodes = models.JSONField(default=list, blank=True)

    licence_kind_required = models.CharField(max_length=20, choices=Licence.KINDS, blank=True)
    insurance_confirmed = models.BooleanField(default=False)

    created_by = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="units_created"
    )
    opened_at = models.DateTimeField(null=True, blank=True)
    trial_until = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="merged_from")
    last_activity_at = models.DateTimeField(null=True, blank=True)

    # Why somebody who already worked in a unit opened this one (owner, 2026-12-25, P15.T30). Nobody approves it.
    SECOND_REASONS = [
        ("town", _("It is in another town")),
        ("people", _("Other people work there with me")),
        ("free", _("The help there is free for everyone")),
        ("not_there", _("The others where I work do not want to do this")),
        ("other", _("Something else")),
    ]
    second_reason = models.CharField(max_length=10, choices=SECOND_REASONS, blank=True, default="")
    second_reason_words = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class PeopleWanted(models.Model):
    """A unit looks for people to work with (owner, 2026-12-25, P15.T30). It only informs (HF-10): whoever is
    interested asks to join, and the unit decides (HF-20)."""

    STATUSES = [("open", _("looking")), ("found", _("found")), ("stopped", _("no longer looking"))]

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="people_wanted")
    item = models.ForeignKey("catalogue.Item", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    what = models.CharField(max_length=120)  # the work in a few words: "baking bread"
    people = models.PositiveSmallIntegerField(default=1)
    hours_per_week = models.PositiveSmallIntegerField(null=True, blank=True)
    text = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=8, choices=STATUSES, default="open")
    found = models.PositiveSmallIntegerField(default=0)
    opened_by = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "people wanted"
        indexes = [models.Index(fields=["status", "unit"])]

    def __str__(self):
        return f"{self.unit.name} looks for {self.people} for {self.what} ({self.status})"

    @property
    def still(self):
        """How many more people are wanted."""
        return max(0, self.people - self.found)


class UnitMembership(models.Model):
    """A member works in a unit. Active while `left_at` is empty."""

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="memberships")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="unit_memberships")
    is_council = models.BooleanField(default=True)
    joined_at = models.DateTimeField()
    left_at = models.DateTimeField(null=True, blank=True)
    # The member id while active, empty after leaving: with the unique constraint, only one active row.
    active_key = models.PositiveIntegerField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["joined_at"]
        constraints = [
            models.UniqueConstraint(fields=["unit", "member", "active_key"], name="unique_active_membership"),
        ]

    def __str__(self):
        return f"{self.member.number} in {self.unit.name}"

    def save(self, *args, **kwargs):
        self.active_key = self.member_id if self.left_at is None else None
        super().save(*args, **kwargs)


class JoinRequest(models.Model):
    STATUSES = [
        ("open", _("waiting for an answer")),
        ("accepted", _("said yes")),
        ("declined", _("said no")),
    ]

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="join_requests")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="join_requests")
    message = models.TextField(blank=True)
    posting = models.ForeignKey(
        PeopleWanted, null=True, blank=True, on_delete=models.SET_NULL, related_name="answers"
    )  # the search this person answered
    status = models.CharField(max_length=10, choices=STATUSES, default="open")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="join_decisions"
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.member.number} asks to join {self.unit.name} ({self.status})"


class CouncilDecision(models.Model):
    KINDS = [
        ("production", _("how we make things")),
        ("admission", _("who joins us")),
        ("rules_change", _("our rules")),
        ("outside_prices", _("selling to people outside Unicorn")),
        ("close_unit", _("closing the workplace")),
        ("guideline", _("a wish of our customers")),
        ("other", _("something else")),
    ]
    STATUSES = [
        ("open", _("waiting for answers")),
        ("approved", _("the answer is yes")),
        ("rejected", _("the answer is no")),
    ]

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="decisions")
    title = models.CharField(max_length=120)
    text = models.TextField(blank=True)
    kind = models.CharField(max_length=16, choices=KINDS, default="other")
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="open")
    opened_by = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="decisions_opened"
    )
    opens_at = models.DateTimeField()
    closes_at = models.DateTimeField()
    result = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"{self.title} ({self.status})"


class CouncilVote(models.Model):
    VOTES = [
        ("yes", _("yes")),
        ("no", _("no")),
        ("abstain", _("I do not mind")),
    ]

    decision = models.ForeignKey(CouncilDecision, on_delete=models.PROTECT, related_name="votes")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="council_votes")
    vote = models.CharField(max_length=8, choices=VOTES)
    voted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["decision", "member"], name="one_vote_per_decision")]

    def __str__(self):
        return f"{self.member.number}: {self.vote}"


class CouncilRules(models.Model):
    """A unit's own rules (the optional custom internal contract). The highest version is the current one."""

    DECISION_RULES = [
        ("consensus", _("Everybody has to agree")),
        ("majority", _("More people say yes than no")),
        ("two_thirds", _("Two out of three have to say yes")),
    ]
    HOURS_APPROVAL = [
        ("any_other_member", _("One other colleague")),
        ("two_members", _("Two colleagues")),
        ("responsible_or_other", _("The contact person, or two colleagues")),
    ]
    ADMISSION = [
        ("open", _("Everybody who wants to")),
        ("council_approves", _("The colleagues have to say yes")),
    ]

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="rules")
    version = models.PositiveIntegerField()
    decision_rule = models.CharField(max_length=12, choices=DECISION_RULES)
    quorum = models.DecimalField(max_digits=4, decimal_places=3)
    vote_days = models.PositiveIntegerField()
    rotation_months = models.PositiveIntegerField()
    hours_approval = models.CharField(max_length=24, choices=HOURS_APPROVAL)
    admission = models.CharField(max_length=20, choices=ADMISSION)
    clauses_md = models.TextField(blank=True)
    adopted_at = models.DateTimeField()
    adopted_by = models.ForeignKey(CouncilDecision, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    template = models.ForeignKey(
        "members.ContractTemplate", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["unit", "-version"]
        constraints = [models.UniqueConstraint(fields=["unit", "version"], name="unique_rules_version")]

    def __str__(self):
        return f"Rules of {self.unit.name}, version {self.version}"


class Responsibility(models.Model):
    """Who holds the council's responsibility. `ends_at` is empty while current."""

    HOW = [
        ("founder", _("opened the workplace")),
        ("rotation", _("it was their turn")),
        ("vote", _("the others chose them")),
        ("handover", _("somebody passed it on")),
    ]

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="responsibilities")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="responsibilities")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    how = models.CharField(max_length=10, choices=HOW)
    declined_by = models.JSONField(default=list, blank=True)  # member ids who declined this turn

    class Meta:
        ordering = ["unit", "-starts_at"]

    def __str__(self):
        return f"{self.member.number} responsible for {self.unit.name}"


class HoursEntry(models.Model):
    """Hours a member worked for one unit, recorded in whole minutes."""

    acted_by = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # the helper, when this was done "on behalf of" the owner (P13.T10)

    ACTIVITIES = [
        ("order", _("made what was ordered")),
        ("booking", _("helped somebody")),
        ("shift", _("worked a shift")),
        ("project", _("project of the plan")),
        ("social", _("helped for free")),
        ("coordination", _("decided together")),
        ("learning", _("learned something")),
        ("own_initiative", _("made something without an order")),
        ("other", _("something else")),
    ]
    STATUSES = [
        ("draft", _("not sent yet")),
        ("submitted", _("waiting for a yes")),
        ("approved", _("right, paid soon")),
        ("rejected", _("not accepted")),
        ("pending_sale", _("paid when it is sold")),
        ("paid", _("paid")),
    ]

    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="hours")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="hours")
    date = models.DateField()
    minutes = models.PositiveIntegerField()  # 1 to 1440
    activity = models.CharField(max_length=16, choices=ACTIVITIES, default="other")
    ref_type = models.CharField(max_length=32, blank=True)
    ref_id = models.CharField(max_length=32, blank=True)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=14, choices=STATUSES, default="draft")
    needs_extra_approval = models.BooleanField(default=False)
    paid_fraction = models.DecimalField(
        max_digits=7, decimal_places=6, default=0
    )  # of own-initiative hours paid so far
    rejection_reason = models.CharField(max_length=300, blank=True)
    # Typed in by hand or with the timer: only in social units and plan projects (owner, 2026-12-20, P15.T21).
    by_hand = models.BooleanField(default=False)
    served_member = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="hours_served"
    )  # named by a worker alone in a unit, who is asked to confirm
    check_ticket = models.ForeignKey(
        "tickets.Ticket", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # the random members' check, when the person served did not confirm
    period = models.ForeignKey("ledger.Period", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    transaction = models.ForeignKey(
        "ledger.Transaction", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["member", "date"]), models.Index(fields=["unit", "status"])]

    def __str__(self):
        return f"{self.member.number}: {self.minutes} min for {self.unit.name} on {self.date}"


class TimerSession(models.Model):
    """A running start/stop timer. A member has at most one."""

    member = models.OneToOneField("members.Member", on_delete=models.PROTECT, related_name="timer")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="+")
    started_at = models.DateTimeField()

    def __str__(self):
        return f"{self.member.number} timer for {self.unit.name}"


class HoursApproval(models.Model):
    """One approval of an hours entry. `approver` is empty when the system approved (one-person, coordination)."""

    entry = models.ForeignKey(HoursEntry, on_delete=models.PROTECT, related_name="approvals")
    approver = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="hours_approvals"
    )
    approved_at = models.DateTimeField()
    reason = models.CharField(max_length=300, blank=True)

    def __str__(self):
        return f"approval of entry {self.entry_id}"
