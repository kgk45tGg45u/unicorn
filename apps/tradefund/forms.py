"""The questions about the shared euros (P08, in everyday words since P15.T35).

The services check everything again. The app never moves money (HF-12): these forms only write down what people say.
"""

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core import countries

from .models import BenefitBill

PRICE = {
    "required": _("Please write what it costs, about."),
    "invalid": _("Please write the price as a number, for example 12.50."),
}
AMOUNT = {
    "required": _("Please write an amount."),
    "invalid": _("Please write the amount as a number, for example 25."),
}


class Money(forms.DecimalField):
    """An amount of money. "12,50" is understood too."""

    def __init__(self, **kwargs):
        super().__init__(min_value=0, max_digits=14, decimal_places=2, **kwargs)
        self.widget = forms.TextInput(attrs={"inputmode": "decimal"})

    def to_python(self, value):
        return super().to_python(value.replace(",", ".") if isinstance(value, str) else value)


class HolderForm(forms.Form):
    """Becoming a euro keeper."""

    currency = forms.ChoiceField(label=_("Which money is in your bank account?"))
    iban = forms.CharField(
        max_length=42,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
        label=_("What is the number of your bank account?"),
        help_text=_("It is called IBAN. You find it on your bank card or on a letter from your bank."),
        error_messages={"required": _("Please write the number of your bank account.")},
    )
    bank_name = forms.CharField(
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
        label=_("What is the name of your bank?"),
    )
    bic = forms.CharField(
        max_length=16,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
        label=_("The code of your bank"),
        help_text=_("It is called BIC. Banks in Europe do not need it any more."),
    )
    separate_account = forms.BooleanField(
        required=False,
        initial=True,
        label=_("This account is only for the euros of all of us"),
        help_text=_("That is best: then they never mix with your own money."),
    )
    iban_shown_to_donors = forms.BooleanField(
        required=False,
        label=_("People who want to give something may see this account number"),
        help_text=_("Then donations can come to your account."),
    )
    accept = forms.BooleanField(
        label=_("I have read what I promise, and I agree"),
        error_messages={"required": _("Please read what you promise, and tick the box.")},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["currency"].choices = countries.money_choices()


class DonateForm(forms.Form):
    amount = Money(label=_("How much do you want to give?"), error_messages=AMOUNT)
    currency = forms.ChoiceField(label=_("In which money?"))
    name = forms.CharField(
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
        label=_("What is your name?"),
        help_text=_("Only the person who gets the donation reads it."),
    )

    def __init__(self, *args, currencies, **kwargs):
        super().__init__(*args, **kwargs)
        names = dict(countries.money_choices())
        self.fields["currency"].choices = [(c, names.get(c, c)) for c in currencies]


class PurchaseForm(forms.Form):
    """Something from a shop, paid with the shared euros."""

    description = forms.CharField(
        max_length=200,
        label=_("What do you need?"),
        error_messages={"required": _("Please write what you need.")},
    )
    est_price = Money(
        label=_("What does it cost, about?"),
        help_text=_("Look it up in a shop. It does not have to be exact."),
        error_messages=PRICE,
    )
    currency = forms.ChoiceField(required=False, initial="EUR", label=_("In which money?"))
    why = forms.CharField(
        max_length=300,
        required=False,
        label=_("What do you need it for?"),
        help_text=_("Members chosen at random read this and say yes or no."),
    )
    seller = forms.CharField(
        max_length=200,
        required=False,
        label=_("Where can it be bought?"),
        help_text=_("The name of the shop, or its address on the internet."),
    )
    seller_iban = forms.CharField(
        max_length=42,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
        label=_("The account number of the shop"),
        help_text=_("Only if they take payments by bank. Then a euro keeper can pay them directly."),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["currency"].choices = countries.money_choices()

    def clean_currency(self):
        return self.cleaned_data["currency"] or "EUR"


BILLS = 3  # how many bills one question can have


class BillForm(forms.Form):
    """One of the bills somebody asks for help with. The fields are called kind1, amount1 … as on the page."""

    def __init__(self, *args, number, **kwargs):
        super().__init__(*args, **kwargs)
        self.number = number
        self.fields[f"kind{number}"] = forms.ChoiceField(
            choices=BenefitBill.KINDS, required=False, label=_("What is it for?")
        )
        self.fields[f"amount{number}"] = Money(
            required=number == 1,
            label=_("How much is it for one month?"),
            error_messages={
                "required": _("Please write how much it is for one month."),
                "invalid": _("Please write the amount as a number, for example 450."),
            },
        )
        self.fields[f"payee{number}"] = forms.CharField(
            required=False,
            max_length=120,
            widget=forms.TextInput(attrs={"autocomplete": "off"}),
            label=_("Who gets the money?"),
            help_text=_("For example your landlord. Leave it empty if you pay the bill yourself and get the euros."),
        )
        self.fields[f"iban{number}"] = forms.CharField(
            required=False,
            max_length=42,
            widget=forms.TextInput(attrs={"autocomplete": "off"}),
            label=_("Their account number"),
            help_text=_("It stands on the bill or in your contract."),
        )

    def rows(self):
        return [self[f"{name}{self.number}"] for name in ("kind", "amount", "payee", "iban")]

    def bill(self) -> dict | None:
        """What the service wants to know, or None for a bill that was left out."""
        d, n = self.cleaned_data, self.number
        if not d.get(f"amount{n}"):
            return None
        return {
            "kind": d[f"kind{n}"] or "other",
            "amount_eur": d[f"amount{n}"],
            "payee_name": d[f"payee{n}"],
            "payee_iban": d[f"iban{n}"],
        }


class IncomeForm(forms.Form):
    income = Money(
        required=False,
        label=_("How many euros do you earn yourself in one month?"),
        help_text=_("What you really get, after tax. Write 0 if you earn nothing."),
        error_messages={"invalid": _("Please write your income as a number, for example 900.")},
    )
