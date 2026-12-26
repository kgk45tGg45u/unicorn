"""What a customer is asked: ordering something, asking for help, and saying how it was (P15.T35)."""

from decimal import Decimal

from django import forms
from django.utils.translation import gettext as _now
from django.utils.translation import gettext_lazy as _

from apps.core import countries
from apps.core.fields import DurationField

from .models import Job

NUMBER = {"invalid": _("Please write a number, for example 2."), "required": _("Please say how many you want.")}


class OrderForm(forms.Form):
    """Ordering a product."""

    quantity = forms.DecimalField(
        min_value=Decimal("0.0001"),
        max_digits=14,
        decimal_places=4,
        initial=1,
        label=_("How many do you want?"),
        error_messages={**NUMBER, "min_value": _("Please say how many you want.")},
    )
    delivery = forms.ChoiceField(
        widget=forms.RadioSelect,
        required=False,
        initial="pickup",
        label=_("How do you get it?"),
        error_messages={"invalid_choice": _("Please choose one.")},
    )
    postcode = forms.CharField(
        max_length=12,
        required=False,
        label=_("To which postcode?"),
        help_text=_("So that we find out who can bring it. You tell them your street in a message."),
    )
    country = forms.ChoiceField(required=False, label=_("In which country?"))
    repeat = forms.ChoiceField(
        choices=[("", _("Just once")), ("week", _("Every week")), ("month", _("Every month"))],
        widget=forms.RadioSelect,
        required=False,
        initial="",
        label=_("Do you want it again and again?"),
        help_text=_("You can stop it whenever you like."),
    )

    def __init__(self, *args, offer, member=None, points=(), **kwargs):
        super().__init__(*args, **kwargs)
        unit = offer.unit
        where = {"place": f"{unit.name}, {unit.town}" if unit.town else unit.name}
        self.fields["delivery"].choices = [
            ("pickup", _now("I collect it\nAt %(place)s.") % where),
            *(
                (
                    f"point:{p.pk}",
                    _now("I collect it at %(name)s\n%(address)s") % {"name": p.name, "address": p.address_public},
                )
                for p in points
            ),
            (
                "deliver",
                _now(
                    "Somebody brings it to me\nIf a member brings it, their work costs UNIQ too. If a parcel service "
                    "brings it, the shared euros of all members pay for it."
                ),
            ),
        ]
        self.fields["country"].choices = countries.country_choices()
        if member is not None:
            self.initial.setdefault("postcode", member.postcode)
            self.initial.setdefault("country", member.country or "DE")

    def clean_delivery(self):
        return self.cleaned_data["delivery"] or "pickup"

    def clean(self):
        data = super().clean()
        if data.get("delivery") == "deliver" and not (data.get("postcode") or "").strip():
            self.add_error("postcode", _("Please write your postcode."))
        return data


class JobForm(forms.Form):
    """Asking for help by the hour, or choosing a time from what somebody marked as free."""

    time = DurationField(step=15, most=100 * 60, label=_("How long do you need?"))
    start = forms.TimeField(
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        label=_("When should it begin?"),
        error_messages={"required": _("Please choose the time."), "invalid": _("Please choose the time.")},
    )
    wished_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        required=False,
        label=_("On which day would you like it?"),
        help_text=_("Leave it empty if any day is fine."),
        error_messages={"invalid": _("Please choose the day.")},
    )
    wished_time = forms.ChoiceField(
        choices=Job.PARTS_OF_DAY,
        required=False,
        initial="",
        widget=forms.RadioSelect,
        label=_("At what time of the day?"),
    )
    note = forms.CharField(
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 500}),
        label=_("What should be done?"),
        help_text=_("The more they know, the better they can help you."),
    )

    def __init__(self, *args, offer, free=None, **kwargs):
        """`free`: a time somebody marked as free (P15.T24). Then the day is known, and the beginning is asked for."""
        super().__init__(*args, **kwargs)
        self.low = offer.job_min_minutes or 60
        self.high = max(offer.job_max_minutes or 0, self.low)
        self.fields["time"].initial = self.low
        if free is None:
            del self.fields["start"]
        else:
            del self.fields["wished_date"], self.fields["wished_time"]
            self.fields["start"].initial = free.starts_at

    @property
    def always_the_same(self) -> bool:
        return self.low == self.high


class ReviewForm(forms.Form):
    stars = forms.ChoiceField(
        choices=[
            ("5", _("Very good")),
            ("4", _("Good")),
            ("3", _("All right")),
            ("2", _("Not so good")),
            ("1", _("Bad")),
        ],
        widget=forms.RadioSelect,
        label=_("How was it?"),
        error_messages={"required": _("Please choose one.")},
    )
    text = forms.CharField(
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "maxlength": 2000}),
        label=_("What was good, and what could be better?"),
        help_text=_("Everyone can read this next to the offer, with your name."),
    )
    as_thanks = forms.BooleanField(
        required=False,
        label=_("Show my words as a thank-you, too"),
        help_text=_("Then they also stand on the page of the workplace."),
    )
