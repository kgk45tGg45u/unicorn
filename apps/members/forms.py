from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core import countries
from apps.core.fields import BirthdayField


class OthersSeeForm(forms.Form):
    """Joining, step 3: how others see you."""

    display_name = forms.CharField(
        label=_("How should others call you?"),
        help_text=_("Every member can see this name. Your first name or a nickname is enough."),
        max_length=60,
        widget=forms.TextInput(attrs={"autocomplete": "nickname"}),
        error_messages={"required": _("Please write a name.")},
    )
    country = forms.ChoiceField(
        label=_("In which country do you live?"),
        help_text=_("Its laws and its money are the ones that count for you."),
        initial="DE",
        error_messages={"invalid_choice": _("Please choose your country from the list.")},
    )
    postcode = forms.CharField(
        label=_("What is your postcode?"),
        help_text=_("So that you find people and things near you. We do not ask for your street."),
        max_length=12,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "postal-code"}),
    )
    currency = forms.ChoiceField(
        label=_("Which money do you use?"),
        help_text=_("Only change this if you use other money than most people in your country."),
        required=False,
        error_messages={"invalid_choice": _("Please choose the money from the list.")},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = countries.country_choices()
        self.fields["currency"].choices = countries.money_choices()

    def clean_currency(self):
        return self.cleaned_data["currency"] or countries.money_of(self.cleaned_data.get("country"))


class PrivateForm(forms.Form):
    """Joining, step 4: what only the contract needs. Kept encrypted (HF-14)."""

    legal_name = forms.CharField(
        label=_("What is your full name?"),
        help_text=_("As it is written in your ID card. We need it for the contract."),
        max_length=120,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
        error_messages={"required": _("Please write your full name.")},
    )
    birth_date = BirthdayField(
        label=_("When were you born?"),
        help_text=_("You have to be 18 or older to join."),
    )
    phone = forms.CharField(
        label=_("What is your phone number?"),
        help_text=_("It only helps us to notice when somebody joins twice."),
        max_length=40,
        required=False,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    receives_benefits = forms.BooleanField(
        label=_("I get money from the state that depends on how much I have"),
        help_text=_(
            "For example basic income support, housing benefit or a student grant. What you get in Unicorn can count "
            "against it. We ask so that we can warn you in time."
        ),
        required=False,
    )


class AboutYouForm(OthersSeeForm, PrivateForm):
    """Both steps at once: the test world fills in the same fields, with the same rules, as everyone."""
