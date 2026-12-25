from django import forms
from django.utils.translation import gettext_lazy as _

from apps.members.models import Licence

from .models import Unit


class OpenUnitForm(forms.Form):
    name = forms.CharField(max_length=80, label=_("Name of the unit"))
    kind = forms.ChoiceField(
        choices=[
            ("service", _("Service: work for people who book or order it (repairs, IT help, cleaning, lessons)")),
            ("production", _("Production: makes things (bread, furniture, clothes)")),
            ("social", _("Social: free services for everyone, paid from the flat tax (care, teaching, culture)")),
            ("courier", _("Courier: delivers orders")),
        ],
        widget=forms.RadioSelect,
        label=_("What kind of unit is it?"),
        initial="service",
    )
    mode = forms.ChoiceField(
        choices=[
            ("on_order", _("When someone orders or books (most services, a carpenter, a tailor)")),
            ("continuous", _("All the time, at a steady rate (a bakery, a kitchen)")),
            ("seasonal", _("In seasons (a farm, preserves)")),
            ("project", _("One project with an end (building a workshop)")),
        ],
        label=_("When does it work?"),
        initial="on_order",
    )
    item = forms.IntegerField(required=False, widget=forms.HiddenInput)  # "I can make this" on the needs board
    description = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}), label=_("What will you do?"), required=False
    )
    town = forms.CharField(max_length=80, label=_("Town"), required=False)
    postcode = forms.CharField(max_length=12, label=_("Postcode"), required=False)
    country = forms.CharField(max_length=2, label=_("Country (two letters)"), required=False)
    licence_kind_required = forms.ChoiceField(
        choices=[("", _("No"))] + list(Licence.KINDS),
        required=False,
        label=_("Does this trade need a licence?"),
        help_text=_("Some trades need a licence by law. You must have it, and it must be verified."),
    )
    insurance_confirmed = forms.BooleanField(
        required=False,
        label=_("The work of this unit is insured (optional)"),
        help_text=_(
            "Not required. Buyers see on each offer whether it is insured, for example by a liability insurance."
        ),
    )
    # Only asked of somebody who already works in a unit (P15.T30)
    reason = forms.ChoiceField(
        choices=Unit.SECOND_REASONS,
        required=False,
        widget=forms.RadioSelect,
        label=_("Why can this work not be done where you already work?"),
        help_text=_("Nobody has to agree. Members can read your answer on the page of the new one."),
    )
    reason_words = forms.CharField(
        max_length=300,
        required=False,
        label=_("The reason in your own words"),
        help_text=_("Only needed for 'Something else'. For example: this work needs its own licence."),
    )

    def __init__(self, *args, second=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not second:
            del self.fields["reason"], self.fields["reason_words"]


class PeopleWantedForm(forms.Form):
    """ "We are looking for people" (P15.T30)."""

    what = forms.CharField(
        max_length=120,
        label=_("For which work do you need people?"),
        help_text=_("In a few words. For example: baking bread, or cleaning flats."),
    )
    people = forms.IntegerField(
        min_value=1,
        max_value=50,
        initial=1,
        label=_("How many people?"),
        help_text=_("When as many people have joined, the search ends by itself."),
    )
    hours_per_week = forms.IntegerField(
        min_value=1,
        max_value=60,
        required=False,
        label=_("About how many hours a week for each? (optional)"),
        help_text=_("For example 10. Leave it empty if it does not matter."),
    )
    text = forms.CharField(
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 500}),
        label=_("Anything people should know? (optional)"),
        help_text=_("For example: early mornings, no experience needed, we show you everything."),
    )


class UnitProfileForm(forms.ModelForm):
    class Meta:
        model = Unit
        fields = ["name", "description", "town", "postcode", "country", "insurance_confirmed"]
        labels = {
            "name": _("Name of the unit"),
            "description": _("What does the unit do?"),
            "town": _("Town"),
            "postcode": _("Postcode"),
            "country": _("Country (two letters)"),
            "insurance_confirmed": _("The work of this unit is insured (optional)"),
        }
        help_texts = {
            "insurance_confirmed": _("Not required. Buyers see on each offer whether it is insured."),
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
