from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Offer, UnitOfMeasure


class _OptionalZeros:
    """Fields whose empty answer means zero (the model's default), so that nobody must type a 0."""

    optional = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.optional:
            self.fields[name].required = False


class ProductOfferForm(_OptionalZeros, forms.ModelForm):
    optional = ("min_batch", "cycle_days", "setup_minutes")

    class Meta:
        model = Offer
        fields = ["batch_size", "min_batch", "cycle_days", "setup_minutes", "direct_minutes_per_batch"]
        labels = {
            "batch_size": _("How many does one batch make?"),
            "min_batch": _("Smallest batch worth starting"),
            "cycle_days": _("Days from start until the batch is ready"),
            "setup_minutes": _("Setup minutes per batch (heating the oven, setting up a machine)"),
            "direct_minutes_per_batch": _("Working minutes per batch, all workers together"),
        }


class ServiceOfferForm(_OptionalZeros, forms.ModelForm):
    optional = ("travel_minutes", "max_per_week")

    class Meta:
        model = Offer
        fields = ["duration_minutes", "capacity", "travel_minutes", "place", "max_per_week"]
        labels = {
            "duration_minutes": _("Minutes per session"),
            "capacity": _("Customers served at once"),
            "travel_minutes": _("Travel minutes (when it happens at the customer's place)"),
            "place": _("Where does it happen?"),
            "max_per_week": _("Most sessions a week (optional)"),
        }


def _product_measures():
    return [(u.code, u.name) for u in UnitOfMeasure.objects.exclude(code__in=["service", "h"]).order_by("name")]


class OfferStartForm(forms.Form):
    """Step 1 of "Add a service or product": what is it? (P15.T20)"""

    name = forms.CharField(
        max_length=120,
        label=_("What is it called?"),
        help_text=_("For example: computer help at home, cleaning a flat, rye bread 750 g, an oak chair."),
    )
    kind = forms.ChoiceField(
        choices=[
            ("service", _("A service: work done for someone")),
            ("product", _("A product: something made that people take with them")),
        ],
        widget=forms.RadioSelect,
        label=_("Is it a service or a product?"),
        initial="service",
    )
    booking = forms.ChoiceField(
        choices=[
            ("sessions", _("Sessions at set times: a class or an appointment that always takes the same time")),
            ("ask", _("A job of some hours: the customer asks, you accept or propose another day")),
            ("free_time", _("A job of some hours: the customer picks one of the free times you mark")),
        ],
        widget=forms.RadioSelect,
        required=False,
        initial="ask",
        label=_("For a service: how do people book it?"),
        help_text=_("A job is paid by the hour: you say how many hours it takes, and the customer chooses."),
    )
    uom = forms.ChoiceField(
        choices=(),
        required=False,
        label=_("For a product: how is it counted?"),
        help_text=_("The price is per piece, per kilogram, per litre and so on."),
    )
    description = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        label=_("Describe it in a few words (optional)"),
    )
    shelf_life_days = forms.IntegerField(
        required=False,
        min_value=1,
        label=_("For a product: how many days does it keep? (leave empty if it keeps)"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["uom"].choices = _product_measures()
        self.fields["uom"].initial = "pc"


class JobOfferForm(forms.Form):
    """Step 2 for a service by the hour (P15.T22): how it is booked and how many hours a job takes."""

    booking_mode = forms.ChoiceField(
        choices=[
            ("ask", _("The customer asks for a job; I accept it or propose another day or other hours")),
            ("free_time", _("The customer picks a start in the free times I mark")),
        ],
        widget=forms.RadioSelect,
        initial="ask",
        label=_("How do people book it?"),
    )
    min_hours = forms.DecimalField(
        min_value=Decimal("0.25"),
        max_value=24,
        decimal_places=2,
        label=_("How many hours does a job take? (the least)"),
        help_text=_("For example 2, or 1.5 for an hour and a half."),
    )
    max_hours = forms.DecimalField(
        min_value=Decimal("0.25"),
        max_value=24,
        decimal_places=2,
        required=False,
        label=_("The most hours of a job (leave empty if a job always takes the same time)"),
        help_text=_("The customer chooses the hours between the least and the most."),
    )
    place = forms.ChoiceField(choices=Offer.PLACES, initial="customer", label=_("Where does it happen?"))
    travel_minutes = forms.IntegerField(
        min_value=0,
        max_value=600,
        required=False,
        label=_("Travel minutes to the customer and back (only at the customer's place)"),
        help_text=_("Travel is paid once per job, not for each hour."),
    )

    def clean(self):
        data = super().clean()
        low, high = data.get("min_hours"), data.get("max_hours")
        if low is not None and high is not None and high < low:
            self.add_error("max_hours", _("The most hours cannot be fewer than the least."))
        return data

    def offer_fields(self):
        """The offer's fields: one hour of work for one customer; hours in whole minutes."""
        data = self.cleaned_data
        low = int(data["min_hours"] * 60)
        high = int((data.get("max_hours") or data["min_hours"]) * 60)
        return {
            "booking_mode": data["booking_mode"],
            "job_min_minutes": low,
            "job_max_minutes": high,
            "duration_minutes": 60,
            "capacity": 1,
            "place": data["place"],
            "travel_minutes": (data.get("travel_minutes") or 0) if data["place"] == "customer" else 0,
        }
