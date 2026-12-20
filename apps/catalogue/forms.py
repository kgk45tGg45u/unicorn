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
