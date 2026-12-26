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
    """A workplace for several people. Somebody who works alone gets one in "Offer my work" (P15.T33)."""

    kind = forms.ChoiceField(
        choices=[
            ("service", _("We help people\nFor example repairs, garden work, cleaning or lessons.")),
            ("production", _("We make things\nFor example bread, furniture or clothes.")),
            (
                "social",
                _("We help for free\nFor example care, teaching or music. Everyone in Unicorn pays for it together."),
            ),
            ("courier", _("We bring things to people\nWhat they have ordered from others.")),
        ],
        widget=forms.RadioSelect,
        label=_("What do you do together?"),
        initial="service",
    )
    mode = forms.ChoiceField(
        choices=WHEN_THINGS_ARE_MADE,
        widget=forms.RadioSelect,
        required=False,
        label=_("When do you make things?"),
        initial="on_order",
    )
    name = forms.CharField(
        max_length=80,
        label=_("What is your workplace called?"),
        help_text=_("Others see this name in the market."),
        error_messages={"required": _("Please give your workplace a name.")},
    )
    description = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        required=False,
        label=_("What do you do there?"),
        help_text=_("A few sentences for people who do not know you yet."),
    )
    town = forms.CharField(max_length=80, label=_("The town"), required=False)
    postcode = forms.CharField(
        max_length=12,
        required=False,
        label=_("The postcode of your workplace"),
        help_text=_("So that people nearby find you. Others see the town, never your street."),
    )
    country = forms.ChoiceField(label=_("In which country is it?"), required=False, initial="DE")
    licence_kind_required = forms.ChoiceField(
        choices=[("", _("No, or I do not know"))] + list(Licence.KINDS),
        required=False,
        label=_("Does the law ask for a licence for this work?"),
        help_text=_(
            "For some work the law asks for one, for example for electric work or for driving a taxi. Then yours has "
            "to stand on the page “What I can do”, and somebody has to have looked at it."
        ),
    )
    insurance_confirmed = forms.BooleanField(
        required=False,
        label=_("Our work is insured"),
        help_text=_(
            "If something breaks or somebody gets hurt, an insurance pays. You do not need one. People see your "
            "answer next to what you offer."
        ),
    )
    # Only asked of somebody who already works in a unit (P15.T30)
    reason = forms.ChoiceField(
        choices=Unit.SECOND_REASONS,
        required=False,
        widget=forms.RadioSelect,
        label=_("Why can this work not be done where you work already?"),
        help_text=_("Nobody has to agree. Others can read your answer on the page of the new workplace."),
    )
    reason_words = forms.CharField(max_length=300, required=False, label=_("Please say it in your own words"))

    def __init__(self, *args, second=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = countries.country_choices()
        if not second:
            del self.fields["reason"], self.fields["reason_words"]

    def clean_mode(self):
        return self.cleaned_data["mode"] or "on_order"  # asked only where things are made


class PeopleWantedForm(forms.Form):
    """ "We are looking for people" (P15.T30)."""

    what = forms.CharField(
        max_length=120,
        label=_("For which work do you need people?"),
        help_text=_("In a few words. For example: baking bread, or cleaning flats."),
        error_messages={"required": _("Please say for which work you need people.")},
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
        label=_("About how long would each of them work?"),
        help_text=_("Leave it empty if it does not matter."),
    )
    text = forms.CharField(
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 500}),
        label=_("What should they know?"),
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
