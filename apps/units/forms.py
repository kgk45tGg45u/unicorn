from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core import countries
from apps.core.fields import DurationField
from apps.members.models import Licence

from .models import Unit
from .services import today

# When a workplace makes things, in everyday words (Unit.MODES)
WHEN_THINGS_ARE_MADE = [
    ("on_order", _("When somebody orders it")),
    ("continuous", _("All the time, about the same amount\nFor example a bakery or a kitchen.")),
    ("seasonal", _("In some months of the year\nFor example on a farm, or for jam.")),
    ("project", _("Once, until it is finished\nFor example building a workshop.")),
]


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
    country = forms.ChoiceField(label=_("In which country is it?"), required=False)

    class Meta:
        model = Unit
        fields = ["name", "description", "mode", "postcode", "town", "country", "insurance_confirmed"]
        labels = {
            "name": _("What is your workplace called?"),
            "description": _("What do you do there?"),
            "mode": _("When do you make things?"),
            "postcode": _("The postcode of your workplace"),
            "town": _("The town"),
            "insurance_confirmed": _("Our work is insured"),
        }
        help_texts = {
            "name": _("Others see this name in the market."),
            "description": _("A few sentences for people who do not know you yet."),
            "postcode": _("So that people nearby find you. Others see the town, never your street."),
            "insurance_confirmed": _(
                "If something breaks or somebody gets hurt, an insurance pays. You do not need one. People see your "
                "answer next to what you offer."
            ),
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 4}), "mode": forms.RadioSelect}
        error_messages = {"name": {"required": _("Please give your workplace a name.")}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = countries.country_choices()
        self.initial["country"] = self.initial.get("country") or "DE"
        if self.instance.kind == "production":  # everything else is done when somebody asks for it (P15.T36)
            self.fields["mode"].choices = WHEN_THINGS_ARE_MADE
        else:
            del self.fields["mode"]


class HandHoursForm(forms.Form):
    """Work that nobody ordered: help that is free for everyone, and projects of the yearly plan (P15.T21, T34)."""

    unit = forms.ChoiceField(label=_("Where did you work?"))
    date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("On which day?"),
        error_messages={"required": _("Please choose the day."), "invalid": _("Please choose the day.")},
    )
    time = DurationField(step=15, label=_("How long did it take?"))
    note = forms.CharField(
        max_length=300,
        required=False,
        label=_("What did you do?"),
    )
    served = forms.CharField(
        max_length=12,
        required=False,
        label=_("Who did you help?"),
        help_text=_(
            "Their member number. They are asked whether your hours are right. Without a number, two members chosen "
            "at random look at them."
        ),
    )

    def __init__(self, *args, units, alone, **kwargs):
        """`alone`: nobody else works in one of these units, so nobody there can look at the hours."""
        super().__init__(*args, **kwargs)
        self.fields["date"].widget.attrs["max"] = today().isoformat()
        self.units = {str(u.pk): u for u in units}
        self.fields["unit"].choices = [(pk, u.name) for pk, u in self.units.items()]
        if len(units) == 1:
            self.fields["unit"].widget = forms.HiddenInput()
            self.initial["unit"] = units[0].pk
        if not alone:
            del self.fields["served"]

    def clean_unit(self):
        return self.units[self.cleaned_data["unit"]]
