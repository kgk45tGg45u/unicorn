"""The questions of the shop for people outside Unicorn (P10, in everyday words since P15.T35)."""

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core import countries


class CheckoutForm(forms.Form):
    """An order by somebody who has no account."""

    quantity = forms.DecimalField(
        min_value=0,
        initial=1,
        label=_("How many do you want?"),
        error_messages={"required": _("Please say how many you want."), "invalid": _("Please write a number.")},
    )
    delivery = forms.ChoiceField(
        choices=[("pickup", _("I collect it")), ("deliver", _("A parcel service brings it to me"))],
        widget=forms.RadioSelect,
        required=False,
        initial="pickup",
        label=_("How do you get it?"),
    )
    postcode = forms.CharField(required=False, max_length=12, label=_("What is your postcode?"))
    name = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
        label=_("What is your name?"),
        error_messages={"required": _("Please write your name.")},
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
        label=_("What is your email address?"),
        help_text=_("We write to you there about your order."),
        error_messages={"required": _("Please write your email address.")},
    )
    address = forms.CharField(
        max_length=400,
        widget=forms.Textarea(attrs={"rows": 3, "autocomplete": "street-address"}),
        label=_("What is your address?"),
        help_text=_("It stands on your invoice, and a parcel goes there."),
        error_messages={"required": _("Please write your address.")},
    )
    country = forms.ChoiceField(initial="DE", label=_("In which country?"))
    read_info = forms.BooleanField(
        label=_("I have read what I should know before I buy"),
        error_messages={"required": _("Please read it and tick the box.")},
    )
    consent = forms.BooleanField(
        label=_("You may keep my name, my address and my email address"),
        help_text=_("Nobody but the seller can read them. We delete them 90 days after you have your order."),
        error_messages={"required": _("Without them nobody can send you anything. Please tick the box.")},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = countries.country_choices()

    def clean(self):
        data = super().clean()
        if data.get("delivery") == "deliver" and not (data.get("postcode") or "").strip():
            self.add_error("postcode", _("Please write your postcode."))
        return data


class SellerForm(forms.Form):
    """Somebody begins to sell for euros, in their own name."""

    trader_name = forms.CharField(
        max_length=120,
        label=_("Which name should stand on your invoices?"),
        help_text=_("Your own name, or the name of your business."),
        error_messages={"required": _("Please write a name.")},
    )
    address = forms.CharField(
        max_length=400,
        widget=forms.Textarea(attrs={"rows": 3}),
        label=_("Which address should stand on your invoices?"),
        error_messages={"required": _("Please write your address.")},
    )
    small_business = forms.BooleanField(
        required=False,
        initial=True,
        label=_("I am a small business"),
        help_text=_(
            "That means: last year you sold for less than 25,000 euros. Then there is no VAT on your invoices "
            "(§ 19 UStG). Your tax office can tell you more."
        ),
    )
    vat_id = forms.CharField(
        max_length=20,
        required=False,
        label=_("Your VAT number"),
        help_text=_("Only if your tax office gave you one."),
    )
    show_iban = forms.BooleanField(
        required=False,
        initial=True,
        label=_("Customers may see my account number"),
        help_text=_("Then they can send you the euros by bank. If not, they pay you in person."),
    )
