"""The form for a suggestion for the plan, in everyday words (P15.T35)."""

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import CATEGORIES


class Number(forms.DecimalField):
    """A number that may be typed with a comma, never below zero."""

    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 0)
        kwargs.setdefault("widget", forms.TextInput(attrs={"class": "short", "inputmode": "decimal"}))
        messages = {
            "invalid": _("Please write a number, for example 40 or 12,50."),
            "min_value": _("Please write a number that is not below zero."),
        }
        super().__init__(error_messages=messages, **kwargs)

    def to_python(self, value):
        return super().to_python(value.strip().replace(",", ".") if isinstance(value, str) else value)


class SuggestionForm(forms.Form):
    KINDS = [
        ("invest", _("Buy or build something\nFor example a new oven for the bakery.")),
        ("focus", _("Do more of something\nFor example repair more bicycles.")),
        ("close", _("Stop something\nFor example stop making candles, because nobody buys them.")),
        ("budget_change", _("Give more or less for something\nFor example more hours for teaching.")),
    ]
    kind = forms.ChoiceField(
        label=_("What do you want?"),
        choices=KINDS,
        widget=forms.RadioSelect,
        error_messages={"required": _("Please choose what kind of suggestion it is.")},
    )
    title = forms.CharField(
        label=_("What do you suggest?"),
        help_text=_("Write it in a few words. For example: a second oven for the bakery"),
        max_length=160,
        error_messages={"required": _("Please write in a few words what you suggest.")},
    )
    brief = forms.CharField(
        label=_("Why is it a good idea?"),
        help_text=_("The members who write the plans read this."),
        widget=forms.Textarea(attrs={"rows": 4}),
        required=False,
    )
    category = forms.ChoiceField(label=_("What is it for?"), choices=CATEGORIES, required=False)
    trade_code = forms.CharField(
        label=_("Which kind of work is it about?"),
        help_text=_("One or two words. For example: baking"),
        max_length=16,
        required=False,
        widget=forms.TextInput(attrs={"list": "kinds-of-work", "class": "middle"}),
    )
    eur = Number(
        label=_("About how many euros does it need?"),
        help_text=_("A rough number is enough. Leave it empty if you do not know it."),
        required=False,
    )
    hours = Number(
        label=_("About how many hours of work does it need?"),
        help_text=_("A rough number is enough. Leave it empty if you do not know it."),
        required=False,
    )

    def payload(self) -> dict:
        """What the plan needs to know, without the empty answers."""
        d = self.cleaned_data
        payload = {"trade_code": d["trade_code"].strip()}
        if d["kind"] in ("invest", "budget_change"):
            payload |= {"eur": str(d["eur"] or ""), "hours": str(d["hours"] or "")}
        if d["kind"] == "budget_change":
            payload["category"] = d["category"]
        return {k: v for k, v in payload.items() if v}
