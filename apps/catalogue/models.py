from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import AppendOnlyModel


class UnitOfMeasure(models.Model):
    DIMENSIONS = [
        ("count", _("number")),
        ("mass", _("weight")),
        ("volume", _("volume")),
        ("length", _("length")),
        ("area", _("area")),
        ("energy", _("energy")),
        ("time", _("time")),
        ("service", _("help")),
        ("distance", _("distance")),
    ]

    code = models.CharField(max_length=12, primary_key=True)
    name = models.CharField(max_length=40)
    dimension = models.CharField(max_length=10, choices=DIMENSIONS)

    def __str__(self):
        return self.name


class Item(models.Model):
    """A kind of thing: "rye bread, 750 g", "haircut". Offers (one per unit) say how it is made."""

    KINDS = [("product", _("thing")), ("service", _("help"))]
    STATUSES = [
        ("active", _("in the market")),
        ("placeholder", _("nobody in Unicorn makes it yet")),
        ("retired", _("not used any more")),
    ]

    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=8, choices=KINDS)
    uom = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="items")
    trade_code = models.CharField(max_length=16, blank=True)
    description = models.TextField(blank=True)
    shelf_life_days = models.PositiveIntegerField(null=True, blank=True)  # empty = keeps; products only
    status = models.CharField(max_length=12, choices=STATUSES, default="active")
    created_by_unit = models.ForeignKey("units.Unit", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["name", "uom"], name="unique_item_name_uom")]

    def __str__(self):
        return f"{self.name} ({self.uom_id})"

    def clean(self):
        if self.kind == "service" and self.uom_id not in ("service", "h"):
            raise ValidationError(_("Help is counted by the hour, or for each person."))
        if self.kind == "service" and self.shelf_life_days is not None:
            raise ValidationError(_("Only things can go bad."))


class Offer(models.Model):
    """One unit's way of making an item: its cycle, recipe and price. Each offer is its own row of the table."""

    STATUSES = [
        ("draft", _("not in the market yet")),
        ("active", _("in the market")),
        ("paused", _("out of the market for now")),
        ("retired", _("not used any more")),
        ("value_error", _("we cannot work out the price")),
    ]
    PLACES = [
        ("unit", _("at their place")),
        ("customer", _("at the customer's place")),
        ("online", _("by phone or computer")),
    ]
    BOOKING_MODES = [
        ("sessions", _("on dates that you enter")),
        ("ask", _("people ask for it")),
        ("free_time", _("people choose a free time")),
    ]
    BASES = [("declared", _("as you think")), ("measured", _("as it really was in the last 3 months"))]

    unit = models.ForeignKey("units.Unit", on_delete=models.PROTECT, related_name="offers")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="offers")
    status = models.CharField(max_length=12, choices=STATUSES, default="draft")
    status_note = models.CharField(max_length=120, blank=True)
    # What this workplace does exactly, in its own words: several can offer the same item (P15.T33)
    description = models.CharField(max_length=1500, blank=True, default="", db_default="")

    # product cycle
    batch_size = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    min_batch = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    cycle_days = models.PositiveIntegerField(default=0)
    setup_minutes = models.PositiveIntegerField(default=0)
    direct_minutes_per_batch = models.PositiveIntegerField(null=True, blank=True)

    # service cycle
    duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    capacity = models.PositiveIntegerField(null=True, blank=True)
    travel_minutes = models.PositiveIntegerField(default=0)
    place = models.CharField(max_length=10, choices=PLACES, default="unit")
    max_per_week = models.PositiveIntegerField(null=True, blank=True)
    # services by the hour (owner, 2026-12-20, P15.T22): one hour of work for one customer; a job takes between
    # the minimum and the maximum (the same for a fixed job), and the customer chooses the hours.
    booking_mode = models.CharField(max_length=10, choices=BOOKING_MODES, default="sessions")
    job_min_minutes = models.PositiveIntegerField(null=True, blank=True)
    job_max_minutes = models.PositiveIntegerField(null=True, blank=True)

    advance_share = models.DecimalField(max_digits=5, decimal_places=4, default=0)
    paused_for_euros = models.BooleanField(default=False)  # the trade fund is short of euros (P08.T10)
    sold_outside = models.BooleanField(default=False)
    outside_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    outside_currency = models.CharField(max_length=3, default="EUR")
    outside_seller = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # the seller of record: a worker of the unit with an active SellerProfile (P10.T01)

    # computed by the value engine only (HF-3)
    declared_hours_per_unit = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    measured_hours_per_unit = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    value_direct = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    value_indirect = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    value_total = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    euro_content = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    # jobs: travel and once-per-job inputs, added to the job's price (P15.T22)
    value_per_job = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    euro_per_job = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    values_computed_at = models.DateTimeField(null=True, blank=True)
    value_basis = models.CharField(max_length=10, choices=BASES, default="declared")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["item__name", "unit__name"]

    def __str__(self):
        return f"{self.item.name} by {self.unit.name}"

    @property
    def is_service(self):
        return self.item.kind == "service"

    @property
    def is_job(self):
        """A service sold by the hour: the customer asks for a job, or picks a free time (P15.T22)."""
        return self.item.kind == "service" and self.booking_mode in ("ask", "free_time")

    def clean(self):
        errors = []
        if self.item_id is None:
            return
        if self.item.kind == "product":
            if not self.batch_size or self.batch_size <= 0:
                errors.append(_("Please say how many you make in one go."))
            if not self.direct_minutes_per_batch or self.direct_minutes_per_batch <= 0:
                errors.append(_("Please say how long the work for one go takes."))
            if self.duration_minutes or self.capacity or self.travel_minutes or self.max_per_week:
                errors.append(_("For things, please leave out how long a date takes and how many people can come."))
        else:
            if not self.duration_minutes or self.duration_minutes <= 0:
                errors.append(_("Please say how long it takes."))
            if not self.capacity or self.capacity < 1:
                errors.append(_("Please say how many people can come at once."))
            if self.batch_size or self.min_batch or self.direct_minutes_per_batch or self.setup_minutes:
                errors.append(_("For help, please leave out how many you make in one go."))
            if self.booking_mode in ("ask", "free_time"):
                if self.duration_minutes != 60 or self.capacity != 1:
                    errors.append(_("Help by the hour is always counted for one hour and one customer."))
                if not self.job_min_minutes:
                    errors.append(_("Please say how long people can ask for you at least."))
                elif self.job_max_minutes and self.job_max_minutes < self.job_min_minutes:
                    errors.append(_("The longest time has to be longer than the shortest one."))
            elif self.job_min_minutes or self.job_max_minutes:
                errors.append(_("For dates that you enter, please leave out how long people can ask for you."))
        if self.item.kind == "product" and self.booking_mode != "sessions":
            errors.append(_("Things are ordered. Only help can be booked."))
        if errors:
            raise ValidationError(errors)


class OfferInput(models.Model):
    """One input of a recipe, per batch (or per session), with where it comes from (docs/04 section 5)."""

    SOURCES = [
        ("unicorn", _("Another workplace makes it")),
        ("own_free", _("I have it")),
        ("buy_outside", _("It is bought in a shop")),
    ]

    # How often a new one is needed (owner, 2026-12-25, P15.T29). Empty: every time.
    RHYTHMS = [
        ("", _("every time")),
        ("lasting", _("one lasts for several, until it is finished")),
        ("month", _("once a month")),
        ("year", _("once a year")),
    ]

    offer = models.ForeignKey(Offer, on_delete=models.CASCADE, related_name="inputs")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="used_as_input")
    quantity_per_batch = models.DecimalField(max_digits=14, decimal_places=4)
    source = models.CharField(max_length=12, choices=SOURCES)
    preferred_supplier = models.ForeignKey(Offer, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    euro_price_estimate = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    currency = models.CharField(max_length=3, default="EUR")
    provided_by = models.ForeignKey("members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=200, blank=True)
    per_job = models.BooleanField(default=False)  # a job's input needed once per job, not for each hour (P15.T22)
    rhythm = models.CharField(max_length=8, choices=RHYTHMS, blank=True, default="")
    # What the quantity is for, counted in jobs, hours, sessions or batches (`counted_in`): as many as one lasts, or
    # as many as the provider expects in the month or year, over all the work that uses it.
    lasts_for = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity_per_batch} {self.item.name} for {self.offer}"

    @property
    def counted_in(self) -> str:
        """What the work of this row is counted in: "job", "hour", "session" or "batch"."""
        if self.offer.is_job:
            return "job" if self.per_job else "hour"
        return "session" if self.offer.is_service else "batch"

    @property
    def how_often(self) -> str:
        from .words import how_often

        return how_often(self)

    @property
    def quantity_per_use(self):
        """What one job, hour, session or batch uses up: the whole quantity, or its share of a thing that lasts.

        The share comes from the recipe alone, never from how many people order (HF-3).
        """
        if not self.rhythm:
            return self.quantity_per_batch
        return self.quantity_per_batch / self.lasts_for if self.lasts_for else self.quantity_per_batch

    @property
    def euro_per_use(self):
        """The euros of one job, hour, session or batch. The trade fund pays them; they never become UNIQ (HF-4)."""
        return self.quantity_per_use * (self.euro_price_estimate or 0) if self.source == "buy_outside" else 0


class OfferTool(models.Model):
    """A durable thing a recipe uses again and again."""

    SOURCES = [
        ("unicorn_owned", _("It belongs to everyone")),
        ("own_free", _("I have it")),
        ("to_buy", _("It has to be bought first")),
    ]

    offer = models.ForeignKey(Offer, on_delete=models.CASCADE, related_name="tools")
    tool_item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="used_as_tool")
    source = models.CharField(max_length=14, choices=SOURCES)
    uses_per_batch = models.DecimalField(max_digits=14, decimal_places=4)
    lifetime_uses = models.DecimalField(max_digits=14, decimal_places=4)
    value_uniq = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    euro_price = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="EUR")
    provided_by = models.ForeignKey("members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.tool_item.name} for {self.offer}"


class OwnFreeConfirmation(models.Model):
    """A monthly question to a member: do you still provide this input? Answered when `confirmed_at` is set."""

    input = models.ForeignKey(OfferInput, on_delete=models.CASCADE, related_name="confirmations")
    month = models.DateField()  # the first of the month
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["input", "month"], name="one_confirmation_per_month")]

    def __str__(self):
        return f"{self.input} {self.month:%Y-%m}"


class ValueRun(models.Model):
    """One computation of all labour values."""

    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    offers = models.PositiveIntegerField(default=0)
    method = models.CharField(max_length=10, default="spsolve")  # spsolve or jacobi
    converged = models.BooleanField(default=True)
    errors = models.JSONField(default=dict, blank=True)  # offer id -> what went wrong

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"value run {self.started_at:%Y-%m-%d %H:%M}"


class OfferValueHistory(AppendOnlyModel):
    """The values of one offer at one run. Append-only: prices have a public history (HF-3)."""

    run = models.ForeignKey(ValueRun, on_delete=models.PROTECT, related_name="history")
    offer = models.ForeignKey(Offer, on_delete=models.PROTECT, related_name="history")
    direct = models.DecimalField(max_digits=18, decimal_places=4)
    indirect = models.DecimalField(max_digits=18, decimal_places=4)
    total = models.DecimalField(max_digits=18, decimal_places=4)
    euro = models.DecimalField(max_digits=18, decimal_places=4)
    basis = models.CharField(max_length=10, default="declared")

    def __str__(self):
        return f"{self.offer} {self.total}"


class JoinForcesSuggestion(models.Model):
    """Two units make the same item and one needs many more hours. Only a suggestion, never an order (HF-10)."""

    STATUSES = [
        ("new", _("new")),
        ("seen", _("seen")),
        ("dismissed", _("not now")),
        ("discussed", _("being talked about")),
    ]

    offer_high = models.ForeignKey(Offer, on_delete=models.CASCADE, related_name="+")
    offer_low = models.ForeignKey(Offer, on_delete=models.CASCADE, related_name="+")
    gap = models.DecimalField(max_digits=10, decimal_places=4)
    status = models.CharField(max_length=10, choices=STATUSES, default="new")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.offer_high} vs {self.offer_low} ({self.status})"


class WorkDraft(models.Model):
    """The answers of "Offer my work" until the last button is pressed (owner, 2026-12-25, P15.T33).

    Only the member sees them. Nobody else can find, order or approve anything of it, and no unit, item or offer
    exists yet, so people who are not verified may prepare their work too (HF-13). Answering is no action in the books
    of Unicorn; pressing "Publish" is, and it is recorded.
    """

    member = models.OneToOneField("members.Member", on_delete=models.CASCADE, related_name="work_draft")
    answers = models.JSONField(default=dict, blank=True)
    done = models.JSONField(default=list, blank=True)  # the steps that are answered
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"work draft of {self.member.number}"
