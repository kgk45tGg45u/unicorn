from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import AppendOnlyModel


class Order(models.Model):
    """One purchase by a member. Its lines hold the offer, the price and the status."""

    acted_by = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # the helper, when this was done "on behalf of" the owner (P13.T10)

    KINDS = [("member", _("member")), ("outside", _("customer from outside"))]
    DELIVERY_MODES = [("pickup", _("pickup"))]  # P12 adds the courier and the carrier

    buyer = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="orders"
    )  # empty for an outside customer's order
    outside_customer = models.ForeignKey(
        "outside.OutsideCustomer", null=True, blank=True, on_delete=models.PROTECT, related_name="orders"
    )
    public_token = models.CharField(max_length=40, blank=True)  # an outside customer opens the order with it
    paid_at = models.DateTimeField(null=True, blank=True)  # outside orders: the seller confirmed the payment
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    kind = models.CharField(max_length=8, choices=KINDS, default="member")
    delivery_mode = models.CharField(max_length=16, choices=DELIVERY_MODES, default="pickup")
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"order {self.pk} of {self.buyer.number if self.buyer_id else 'an outside customer'}"


class OrderLine(models.Model):
    """One offer, one quantity, one price. The price is fixed at ordering (HF-3)."""

    PLACED, FROM_STOCK, IN_PRODUCTION, READY = "placed", "from_stock", "in_production", "ready"
    HANDED_OVER, DELIVERED, REFUSED, CANCELLED = "handed_over", "delivered", "refused", "cancelled"
    STATUSES = [
        (PLACED, _("ordered")),
        (FROM_STOCK, _("there already")),
        (IN_PRODUCTION, _("being made")),
        (READY, _("ready")),
        (HANDED_OVER, _("handed over")),
        (DELIVERED, _("delivered")),
        (REFUSED, _("not wanted any more")),
        (CANCELLED, _("cancelled")),
    ]

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="lines")
    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="order_lines")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    price_uniq = models.DecimalField(max_digits=18, decimal_places=4)  # per unit, as it was when ordered (HF-3)
    total_uniq = models.DecimalField(max_digits=18, decimal_places=4)
    # an outside customer's line: the euro price at ordering, the seller, and the hours inside it (no UNIQ move: HF-4)
    price_eur = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    seller = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="outside_lines"
    )
    value_at_order = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    hold = models.ForeignKey("ledger.Hold", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=14, choices=STATUSES, default=PLACED)
    due_date = models.DateField(null=True, blank=True)
    production_order = models.ForeignKey(
        "ProductionOrder", null=True, blank=True, on_delete=models.PROTECT, related_name="lines"
    )
    stock_lot = models.ForeignKey("StockLot", null=True, blank=True, on_delete=models.PROTECT, related_name="lines")
    handed_over_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    disputed_at = models.DateTimeField(null=True, blank=True)
    dispute_text = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["offer", "status"])]
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="orderline_quantity_positive")]

    def __str__(self):
        return f"{self.quantity} x {self.offer} ({self.status})"


class ProductionOrder(models.Model):
    """One batch (or one week of a continuous unit) that a unit makes for orders, the shelf or other units."""

    ORIGINS = [
        ("orders", _("orders")),
        ("advance", _("made ahead")),
        ("own_initiative", _("made without an order")),
        ("input_request", _("for another workplace")),
    ]
    STATUSES = [
        ("open", _("not started")),
        ("started", _("being made")),
        ("done", _("done")),
        ("cancelled", _("cancelled")),
    ]

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="production_orders")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)  # what the batch will make
    quantity_assigned = models.DecimalField(max_digits=14, decimal_places=4, default=0)  # promised to lines and units
    origin = models.CharField(max_length=14, choices=ORIGINS, default="orders")
    status = models.CharField(max_length=10, choices=STATUSES, default="open")
    PURPOSES = [
        ("members", _("for members")),
        ("outside", _("for customers from outside")),
        ("accumulation", _("for all of us")),
    ]
    purpose = models.CharField(max_length=12, choices=PURPOSES, default="members")
    due_date = models.DateField()
    week_start = models.DateField(null=True, blank=True)  # the Monday, for a continuous unit's weekly order
    started_at = models.DateTimeField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    quantity_done = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date", "id"]
        indexes = [models.Index(fields=["offer", "status"])]

    def __str__(self):
        return f"{self.quantity} x {self.offer} due {self.due_date} ({self.status})"


class WeeklyPlan(models.Model):
    """How much a continuous unit makes each week of an offer, as its council decided."""

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="weekly_plans")
    quantity_per_week = models.DecimalField(max_digits=14, decimal_places=4)
    set_by = models.ForeignKey(
        "units.CouncilDecision", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    valid_from = models.DateField()

    class Meta:
        ordering = ["offer", "-valid_from", "-id"]

    def __str__(self):
        return f"{self.quantity_per_week} a week of {self.offer} from {self.valid_from}"


class PurchaseNeed(models.Model):
    """What a unit must buy from outside in a month for its recipes. Phase 08 turns these into purchase requests."""

    STATUSES = [("open", _("open")), ("requested", _("asked for")), ("covered", _("bought"))]

    unit = models.ForeignKey("units.Unit", on_delete=models.PROTECT, related_name="purchase_needs")
    item = models.ForeignKey("catalogue.Item", on_delete=models.PROTECT, related_name="purchase_needs")
    month = models.DateField()  # the first of the month
    quantity = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    euro_estimate = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="EUR")
    status = models.CharField(max_length=10, choices=STATUSES, default="open")

    class Meta:
        ordering = ["month", "unit", "item"]
        indexes = [models.Index(fields=["unit", "item", "month", "status"])]

    def __str__(self):
        return f"{self.quantity} {self.item.name} for {self.unit.name} in {self.month:%Y-%m}"


class InputRequest(models.Model):
    """One input a production order, a job or a session needs, and where it comes from. No UNIQ move between units
    (HF-5). A service's inputs are asked for when a job is agreed or a session gets its first booking (P15.T26)."""

    SOURCES = [
        ("unicorn", _("made in Unicorn")),
        ("own_free", _("somebody has it")),
        ("buy_outside", _("bought in a shop")),
    ]
    STATUSES = [
        ("open", _("open")),
        ("confirmed", _("confirmed")),
        ("delivered", _("delivered")),
        ("received", _("received")),
        ("cancelled", _("cancelled")),
    ]

    production_order = models.ForeignKey(
        ProductionOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="input_requests"
    )
    job = models.ForeignKey(
        "market.Job", null=True, blank=True, on_delete=models.PROTECT, related_name="input_requests"
    )
    slot = models.ForeignKey(
        "market.ServiceSlot", null=True, blank=True, on_delete=models.PROTECT, related_name="input_requests"
    )
    supply = models.ForeignKey(
        "market.RunningSupply", null=True, blank=True, on_delete=models.PROTECT, related_name="requests"
    )  # a thing that lasts, or is needed every month or year: it serves many jobs, not one (P15.T29)
    offer_input = models.ForeignKey(
        "catalogue.OfferInput", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    item = models.ForeignKey("catalogue.Item", on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    source = models.CharField(max_length=12, choices=SOURCES)
    supplier_offer = models.ForeignKey(
        "catalogue.Offer", null=True, blank=True, on_delete=models.PROTECT, related_name="supplies"
    )
    child_production_order = models.ForeignKey(
        ProductionOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="serves_requests"
    )
    provided_by = models.ForeignKey("members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    purchase_need = models.ForeignKey(
        PurchaseNeed, null=True, blank=True, on_delete=models.PROTECT, related_name="requests"
    )
    euro_each = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    currency = models.CharField(max_length=3, default="EUR")
    status = models.CharField(max_length=10, choices=STATUSES, default="open")
    due_date = models.DateField()
    delivered_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date", "id"]
        indexes = [models.Index(fields=["production_order", "status"])]

    def __str__(self):
        return f"{self.quantity} {self.item.name} for {self.consumer_offer} ({self.status})"

    @property
    def consumer_offer(self):
        """The offer whose work needs this input: a production order's, a job's, a session's or a thing in use's."""
        owner = self.production_order or self.job or self.slot or self.supply
        return owner.offer if owner is not None else None

    @property
    def consumer_unit(self):
        offer = self.consumer_offer
        return offer.unit if offer is not None else None

    @property
    def for_a_service(self):
        """An input that a service unit does (some hours of its work), not a product from a batch."""
        return self.source == "unicorn" and self.supplier_offer_id and self.child_production_order_id is None

    @property
    def on_its_way(self):
        """Handed over already, or the trade fund was already asked to buy it: too late to give it back."""
        if self.status in ("delivered", "received"):
            return True
        return self.purchase_need_id is not None and self.purchase_need.status in ("requested", "covered")

    @property
    def arrived(self):
        """In the unit's hands. A bought thing arrives when the unit confirms the trade fund's delivery."""
        if self.source == "buy_outside":
            return self.purchase_need_id is not None and self.purchase_need.status == "covered"
        return self.status == "received"


class RunningSupply(models.Model):
    """A needed thing in use (owner, 2026-12-25, P15.T29; docs/04 section 5): it lasts for several jobs until it is
    finished, or it is needed once a month or once a year. One serves all the work of its unit that needs it."""

    RHYTHMS = [
        ("lasting", _("lasts until it is finished")),
        ("month", _("for one month")),
        ("year", _("for one year")),
    ]
    STATUSES = [("in_use", _("in use")), ("finished", _("finished")), ("cancelled", _("cancelled"))]

    unit = models.ForeignKey("units.Unit", on_delete=models.PROTECT, related_name="things_in_use")
    item = models.ForeignKey("catalogue.Item", on_delete=models.PROTECT, related_name="+")
    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="+")  # whose work asked first
    rhythm = models.CharField(max_length=8, choices=RHYTHMS)
    quantity = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)  # empty: it ends when somebody says it is finished
    used_share = models.DecimalField(max_digits=12, decimal_places=6, default=0)  # 1 = as much work as was expected
    status = models.CharField(max_length=10, choices=STATUSES, default="in_use")
    finished_at = models.DateTimeField(null=True, blank=True)
    broke = models.BooleanField(default=False)  # broken or lost: says nothing about how long one lasts
    told_at = models.DateTimeField(null=True, blank=True)  # the real work was compared, and the unit was told
    # What the expected work must be multiplied by to fit the real work; empty when nothing waits for an answer.
    real_factor = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_on", "id"]
        verbose_name_plural = "running supplies"
        indexes = [models.Index(fields=["unit", "item", "rhythm", "status"])]

    def __str__(self):
        return f"{self.item.name} in use by {self.unit.name} ({self.rhythm}, {self.status})"


class StockLot(models.Model):
    """Products on a unit's shelf: made ahead, made on the unit's own initiative, or refused by a buyer."""

    ORIGINS = [
        ("advance", _("made ahead")),
        ("own_initiative", _("made without an order")),
        ("refused", _("somebody did not want it any more")),
    ]
    STATUSES = [("available", _("available")), ("sold_out", _("sold out")), ("written_off", _("nobody bought it"))]

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="stock_lots")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_left = models.DecimalField(max_digits=14, decimal_places=4)
    made_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    origin = models.CharField(max_length=14, choices=ORIGINS)
    status = models.CharField(max_length=12, choices=STATUSES, default="available")
    production_order = models.ForeignKey(
        ProductionOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="stock_lots"
    )

    class Meta:
        ordering = ["made_at", "id"]
        indexes = [models.Index(fields=["offer", "status"])]

    def __str__(self):
        return f"{self.quantity_left} of {self.quantity} {self.offer} ({self.status})"

    def save(self, *args, **kwargs):
        if self.offer.item.kind == "service":  # HF-9: services cannot be stored
            raise ValueError("A service cannot be put on a shelf.")
        super().save(*args, **kwargs)


class WasteRecord(AppendOnlyModel):
    """Products nobody bought, written off. The next tax balance takes their hours back (HF-9)."""

    lot = models.ForeignKey(StockLot, on_delete=models.PROTECT, related_name="waste")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    hours = models.DecimalField(max_digits=18, decimal_places=4)  # quantity x the offer's value when written off
    period = models.ForeignKey("ledger.Period", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.quantity} wasted ({self.hours} h)"


class ServiceSlot(models.Model):
    """One session of a service at a time. A service cannot be stored (HF-9): an unused hour is gone."""

    STATUSES = [("open", _("open")), ("full", _("full")), ("cancelled", _("cancelled")), ("done", _("done"))]

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="slots")
    provider = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="slots")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity_left = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=STATUSES, default="open")
    hours_entry = models.ForeignKey(
        "units.HoursEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # the provider's hours for this session, made once
    idle_minutes = models.PositiveIntegerField(default=0)  # the empty seats' share of the session, for the idle light
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at", "id"]
        indexes = [models.Index(fields=["offer", "status", "starts_at"])]

    def __str__(self):
        return f"{self.offer} at {self.starts_at:%Y-%m-%d %H:%M}"


class Booking(models.Model):
    """A customer's seat in a slot. The price is fixed at booking (HF-3)."""

    acted_by = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # the helper, when this was done "on behalf of" the owner (P13.T10)

    STATUSES = [
        ("booked", _("booked")),
        ("performed", _("waits for a yes")),
        ("confirmed", _("confirmed")),
        ("disputed", _("a problem was reported")),
        ("no_show", _("did not come")),
        ("cancelled", _("cancelled")),
    ]

    slot = models.ForeignKey(ServiceSlot, on_delete=models.PROTECT, related_name="bookings")
    customer = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="bookings")
    price_uniq = models.DecimalField(max_digits=18, decimal_places=4)
    hold = models.ForeignKey("ledger.Hold", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=STATUSES, default="booked")
    performed_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    dispute_text = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["customer", "status"])]

    def __str__(self):
        return f"{self.customer.number} in {self.slot} ({self.status})"


class StandingOrder(models.Model):
    """A repeating order for a product, for example a vegetable box every week. Each delivery is a new order line."""

    EVERY = [("week", _("every week")), ("month", _("every month"))]
    STATUSES = [("active", _("running")), ("paused", _("stopped for now")), ("ended", _("ended"))]

    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="standing_orders")
    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="standing_orders")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    every = models.CharField(max_length=6, choices=EVERY)
    next_date = models.DateField()
    status = models.CharField(max_length=8, choices=STATUSES, default="active")
    last_result = models.CharField(max_length=200, blank=True)  # what happened the last time it ran
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["next_date", "id"]
        indexes = [models.Index(fields=["status", "next_date"])]
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="standing_quantity_positive")]

    def __str__(self):
        return f"{self.quantity} x {self.offer} {self.get_every_display()} ({self.status})"


class Sale(models.Model):
    """Paying in person: the seller makes a sale in the app, the buyer scans its QR code and confirms."""

    STATUSES = [("open", _("open")), ("paid", _("paid")), ("expired", _("too late"))]

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="sales")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    seller = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="sales_made")
    code = models.CharField(max_length=10, unique=True)
    amount_uniq = models.DecimalField(max_digits=18, decimal_places=4)  # the price at the time of the sale (HF-3)
    status = models.CharField(max_length=8, choices=STATUSES, default="open")
    expires_at = models.DateTimeField()
    buyer = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="sales_bought"
    )
    stock_lot = models.ForeignKey(StockLot, null=True, blank=True, on_delete=models.PROTECT, related_name="sales")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"sale {self.code} of {self.quantity} {self.offer} ({self.status})"


class PlausibilityRecord(models.Model):
    """One monthly check of an offer: do the hours paid and the inputs ordered fit the output delivered?"""

    KINDS = [("hours", _("hours and what was made")), ("inputs", _("what was needed and what was made"))]

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.CASCADE, related_name="plausibility")
    month = models.DateField()  # the first of the month
    kind = models.CharField(max_length=8, choices=KINDS)
    value = models.DecimalField(max_digits=12, decimal_places=4)  # the gap (hours) or the ratio (inputs)
    flagged = models.BooleanField(default=False)
    notified = models.BooleanField(default=False)

    class Meta:
        ordering = ["-month", "offer"]
        constraints = [models.UniqueConstraint(fields=["offer", "month", "kind"], name="one_plausibility_per_month")]

    def __str__(self):
        return f"{self.offer} {self.month:%Y-%m} {self.kind}: {self.value}"


class FreeTime(models.Model):
    """A time when a provider is free for jobs of one offer; customers pick a start in it (P15.T24)."""

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="free_times")
    provider = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="free_times")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    removed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at", "id"]
        indexes = [models.Index(fields=["offer", "starts_at"])]

    def __str__(self):
        return f"{self.provider.number} free for {self.offer} from {self.starts_at:%Y-%m-%d %H:%M}"


class Job(models.Model):
    """A service by the hour (owner, 2026-12-20, P15.T23): the customer chooses the hours, the provider does the work,
    and the real hours are paid when the customer confirms. Prices are fixed when the job is asked for (HF-3)."""

    acted_by = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )  # the helper, when this was done "on behalf of" the customer (P13.T10)

    STATUSES = [
        ("asked", _("waiting for an answer")),
        ("proposed", _("another time was proposed")),
        ("booked", _("agreed")),
        ("done", _("done, waiting for a yes")),
        ("confirmed", _("confirmed")),
        ("disputed", _("a problem was reported")),
        ("declined", _("they could not do it")),
        ("cancelled", _("cancelled")),
        ("no_show", _("nobody was there")),
    ]
    PARTS_OF_DAY = [
        ("", _("any time")),
        ("morning", _("in the morning")),
        ("afternoon", _("in the afternoon")),
        ("evening", _("in the evening")),
    ]

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="jobs")
    customer = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="jobs_asked")
    provider = models.ForeignKey(
        "members.Member", null=True, blank=True, on_delete=models.PROTECT, related_name="jobs_done"
    )
    free_time = models.ForeignKey(FreeTime, null=True, blank=True, on_delete=models.PROTECT, related_name="jobs")
    status = models.CharField(max_length=10, choices=STATUSES, default="asked")
    minutes = models.PositiveIntegerField()  # the hours agreed
    wished_date = models.DateField(null=True, blank=True)
    wished_time = models.CharField(max_length=10, choices=PARTS_OF_DAY, blank=True)
    note = models.CharField(max_length=500, blank=True)  # the customer's message
    starts_at = models.DateTimeField(null=True, blank=True)  # agreed
    proposed_minutes = models.PositiveIntegerField(null=True, blank=True)
    proposed_starts_at = models.DateTimeField(null=True, blank=True)
    proposal_note = models.CharField(max_length=300, blank=True)
    travel_minutes = models.PositiveIntegerField(default=0)  # paid to the provider once per job
    price_per_hour = models.DecimalField(max_digits=18, decimal_places=4)  # fixed when asked (HF-3)
    price_per_job = models.DecimalField(max_digits=18, decimal_places=4)
    price_uniq = models.DecimalField(max_digits=18, decimal_places=4)  # for the hours agreed
    free = models.BooleanField(default=False)  # a social unit's job: nothing is held or charged
    hold = models.ForeignKey("ledger.Hold", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    real_minutes = models.PositiveIntegerField(null=True, blank=True)  # reported by the provider
    paid_minutes = models.PositiveIntegerField(null=True, blank=True)  # the hours finally paid
    charged_uniq = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    hours_entry = models.ForeignKey(
        "units.HoursEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    dispute_text = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    agreed_at = models.DateTimeField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["customer", "status"]), models.Index(fields=["status", "done_at"])]

    def __str__(self):
        return f"job {self.pk}: {self.minutes} min of {self.offer.item.name} for {self.customer.number}"

    @property
    def extra_minutes(self):
        """Hours reported beyond the hours agreed, which the customer must accept."""
        return max(0, (self.real_minutes or 0) - self.minutes)


class Conversation(models.Model):
    """'Ask the provider' (owner, 2026-12-20, P15.T25): messages between one member and the unit of one offer.

    Only the member and the unit's workers read it.
    """

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="conversations")
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="conversations")
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_message_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["offer", "member"], name="one_conversation_per_offer")]

    def __str__(self):
        return f"conversation {self.pk} about {self.offer}"


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.PROTECT, related_name="messages")
    author = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="messages_written")
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"message {self.pk} in conversation {self.conversation_id}"


class Review(models.Model):
    """What a buyer or customer says about an offer. It goes to the unit's council as feedback and never touches
    prices, pay or the order in which offers are listed (HF-3, HF-10)."""

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.PROTECT, related_name="reviews")
    order_line = models.OneToOneField(OrderLine, null=True, blank=True, on_delete=models.PROTECT, related_name="review")
    booking = models.OneToOneField(Booking, null=True, blank=True, on_delete=models.PROTECT, related_name="review")
    job = models.OneToOneField(Job, null=True, blank=True, on_delete=models.PROTECT, related_name="review")
    author = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="reviews")
    stars = models.PositiveSmallIntegerField()
    text = models.TextField(blank=True)
    as_thanks = models.BooleanField(default=False)  # also shown as a thank-you on the unit page
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(stars__gte=1, stars__lte=5), name="review_stars_1_to_5"),
            models.CheckConstraint(
                condition=models.Q(order_line__isnull=False, booking__isnull=True, job__isnull=True)
                | models.Q(order_line__isnull=True, booking__isnull=False, job__isnull=True)
                | models.Q(order_line__isnull=True, booking__isnull=True, job__isnull=False),
                name="review_of_one_thing_or_job",
            ),
        ]

    def __str__(self):
        return f"{self.stars} stars for {self.offer}"


class WaitingListEntry(models.Model):
    """'Tell me when it is available.' Shown on the needs board as wanted."""

    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="waiting")
    item = models.ForeignKey("catalogue.Item", on_delete=models.PROTECT, related_name="waiting")
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    created_at = models.DateTimeField(auto_now_add=True)
    fulfilled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["item", "fulfilled_at"])]

    def __str__(self):
        return f"{self.member.number} waits for {self.item.name}"


class SearchMiss(models.Model):
    """A search with no result, counted by area and text. The searcher is never stored (docs/06 section 7)."""

    area = models.CharField(max_length=2)  # the first two digits of the searcher's postcode
    text = models.CharField(max_length=120)  # lower case, trimmed
    month = models.DateField()  # the first of the month
    count = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-month", "-count"]
        constraints = [models.UniqueConstraint(fields=["area", "text", "month"], name="one_miss_row_per_month")]

    def __str__(self):
        return f"{self.text} in {self.area} ({self.count})"


class DemandSignal(models.Model):
    """Members' demand against supply for one offer in one month (docs/03 section 9). Only a suggestion (HF-15)."""

    FLAGS = [("", ""), ("wanted", _("wanted")), ("less", _("less is wanted"))]

    offer = models.ForeignKey("catalogue.Offer", on_delete=models.CASCADE, related_name="demand_signals")
    month = models.DateField()  # the first of the month
    demand = models.DecimalField(max_digits=14, decimal_places=4)  # ordered + waiting
    supply = models.DecimalField(max_digits=14, decimal_places=4)  # made ahead + made
    ratio = models.DecimalField(max_digits=10, decimal_places=4)
    flag = models.CharField(max_length=8, choices=FLAGS, blank=True, default="")

    class Meta:
        ordering = ["-month", "offer"]
        constraints = [models.UniqueConstraint(fields=["offer", "month"], name="one_signal_per_offer_month")]

    def __str__(self):
        return f"{self.offer} {self.month:%Y-%m}: {self.ratio}"
