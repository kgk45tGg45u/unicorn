"""The questions of "Offer my work", one small form for each step (P15.T33).

`answers()` gives what is kept in the draft: only plain text and numbers, because it is kept as JSON.
"""

from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core.fields import DurationField
from apps.units.models import Unit

from . import offering
from .models import Item, OfferInput, UnitOfMeasure


class _Step(forms.Form):
    def __init__(self, *args, answers=None, **kwargs):
        self.before = answers or {}
        kwargs.setdefault("initial", {}).update({k: v for k, v in self.before.items() if v not in (None, "")})
        super().__init__(*args, **kwargs)

    def answers(self) -> dict:
        return {k: str(v) if isinstance(v, Decimal) else v for k, v in self.cleaned_data.items()}


def _cards(field, pictures):
    field.pictures = pictures
    return field


class WhatForm(_Step):
    kind = _cards(
        forms.ChoiceField(
            choices=[
                ("service", _("I do something for people\nFor example garden help, repairs, lessons or haircuts.")),
                ("product", _("I make something\nFor example bread, clothes, furniture or jam.")),
                (
                    "free",
                    _(
                        "I help, and nobody has to pay for it\nFor example visits, care or help with letters. "
                        "You get your UNIQ all the same: everyone pays your hours together, through the tax."
                    ),
                ),
            ],
            widget=forms.RadioSelect,
            label=_("What do you want to do?"),
            error_messages={"required": _("Please choose one.")},
        ),
        {"service": "serve", "product": "make", "free": "free"},
    )
    name = forms.CharField(
        max_length=120,
        label=_("What is it called?"),
        help_text=_("Two or three words that other people would look for."),
        error_messages={"required": _("Please give it a name.")},
    )
    description = forms.CharField(
        max_length=1500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        label=_("What do you do exactly?"),
        help_text=_("Tell people what they get, and what is not part of it."),
    )


class WhereForm(_Step):
    where = forms.ChoiceField(
        widget=forms.RadioSelect,
        label=_("Where will you do this work?"),
        error_messages={"required": _("Please choose one.")},
    )
    unit_name = forms.CharField(
        max_length=80,
        required=False,
        label=_("What should your workplace be called?"),
        help_text=_("Others see this name in the market. You can offer more things there later."),
    )
    mode = forms.ChoiceField(
        choices=[
            ("on_order", _("When somebody orders it")),
            ("continuous", _("All the time, about the same amount\nFor example a bakery or a kitchen.")),
            ("seasonal", _("In some months of the year\nFor example on a farm, or for jam.")),
            ("project", _("Once, until it is finished\nFor example building a workshop.")),
        ],
        required=False,
        initial="on_order",
        widget=forms.RadioSelect,
        label=_("When do you make it?"),
    )
    postcode = forms.CharField(max_length=12, required=False, label=_("The postcode of your workplace"))
    town = forms.CharField(max_length=80, required=False, label=_("The town"))
    reason = forms.ChoiceField(
        choices=Unit.SECOND_REASONS,
        required=False,
        widget=forms.RadioSelect,
        label=_("Why can you not do it where you already work?"),
        help_text=_("Nobody has to agree. Members can read your answer on the page of the new workplace."),
    )
    reason_words = forms.CharField(max_length=300, required=False, label=_("The reason in your own words"))

    def __init__(self, *args, member, mine, needs_reason, **kwargs):
        super().__init__(*args, **kwargs)
        self.mine = mine
        self.needs_reason = needs_reason
        rows = [(str(u.pk), "\n".join(w for w in (u.name, u.town) if w)) for u in mine]
        self.fields["where"].choices = [
            *rows,
            ("new", _("Somewhere else\nOnly if this work does not fit where you work already.")),
        ]
        if not mine:
            del self.fields["where"]
        if self.before.get("kind") != "product":
            del self.fields["mode"]
        if not needs_reason:
            del self.fields["reason"], self.fields["reason_words"]
        if not self.initial.get("unit_name"):
            self.initial["unit_name"] = offering.own_name(member, self.before)
        if mine:
            self.initial["where"] = str(self.before.get("where") or mine[0].pk)
        if not self.initial.get("postcode"):
            self.initial["postcode"] = member.postcode
        if not self.initial.get("town"):
            self.initial["town"] = _town_of(member.country, self.initial["postcode"])

    def clean(self):
        data = super().clean()
        if self.mine and data.get("where") != "new":
            return data
        if not (data.get("unit_name") or "").strip():
            self.add_error("unit_name", _("Please give your workplace a name."))
        if self.needs_reason:
            if not data.get("reason"):
                self.add_error("reason", _("Please choose a reason."))
            elif data["reason"] == "other" and not (data.get("reason_words") or "").strip():
                self.add_error("reason_words", _("Please write the reason in a few words."))
        return data

    def answers(self):
        chosen = self.cleaned_data.get("where", "new")
        if chosen != "new":
            return {"where": int(chosen)}
        return {**super().answers(), "where": "new"}


def _town_of(country, postcode) -> str:
    from apps.logistics import geo

    point = geo.point_of(country, postcode) if postcode else None
    return point.town if point is not None else ""


class HowForm(_Step):
    """For work that is done for people, paid or free."""

    booking = forms.ChoiceField(
        choices=[
            ("ask", _("They ask me\nYou get a message. You say yes, or you propose another time.")),
            ("free_time", _("They choose a time\nYou write down when you are free, and they pick a time from that.")),
            ("sessions", _("I set the dates\nFor a class, a course or a group: people book a place.")),
        ],
        widget=forms.RadioSelect,
        initial="ask",
        label=_("How do people get it?"),
        error_messages={"required": _("Please choose one.")},
    )
    place = forms.ChoiceField(
        choices=[
            ("customer", _("At their place\nYou go there.")),
            ("unit", _("At my place\nThey come to you.")),
            ("online", _("By phone or computer\nNobody has to go anywhere.")),
        ],
        widget=forms.RadioSelect,
        initial="customer",
        label=_("Where does it happen?"),
        error_messages={"required": _("Please choose one.")},
    )
    travel = DurationField(
        least=0,
        most=600,
        required=False,
        label=_("How long are you on the way, there and back?"),
        help_text=_("About. The way is work too: it is paid once for each visit."),
    )

    def __init__(self, *args, item=None, **kwargs):
        super().__init__(*args, **kwargs)
        if item is not None:  # people wait for this item: it keeps its measure, an hour or a session
            by_hour = item.uom_id == "h"
            field = self.fields["booking"]
            field.choices = [c for c in field.choices if (c[0] != "sessions") == by_hour]
            if self.initial.get("booking") not in dict(field.choices):
                self.initial["booking"] = field.choices[0][0]


class HowProductForm(_Step):
    uom = forms.ChoiceField(
        label=_("How do you count it?"),
        help_text=_("The price is for one of these."),
        initial="pc",
    )
    keeps = forms.IntegerField(
        min_value=1,
        max_value=3650,
        required=False,
        label=_("How many days does it keep?"),
        help_text=_("Leave it empty if it does not go bad."),
        error_messages={"invalid": _("Please write a number of days, for example 5.")},
    )

    def __init__(self, *args, item=None, **kwargs):
        super().__init__(*args, **kwargs)
        if item is None and not self.initial.get("uom"):  # others make it already: count it the way they do
            same = Item.objects.filter(name__iexact=self.before.get("name", ""), kind="product")
            first = same.exclude(status="retired").first()
            if first is not None:
                self.initial["uom"] = first.uom_id
        self.fields["uom"].choices = measures(only=item.uom_id if item is not None else None)


def measures(only=None) -> list:
    """What things are counted in, pieces first."""
    rows = UnitOfMeasure.objects.exclude(code__in=["service", "h"])
    rows = rows.filter(code=only) if only else rows
    return sorted(((u.code, u.name) for u in rows), key=lambda c: (c[0] != "pc", c[1]))


class JobTimeForm(_Step):
    least = DurationField(
        step=15,
        initial=60,
        label=_("How long does it take at least?"),
        help_text=_("The shortest visit that makes sense for you."),
    )
    most = DurationField(
        step=15,
        initial=240,
        label=_("How long does it take at most?"),
        help_text=_("People choose a time between the two. Is it always the same? Then write the same twice."),
    )

    def clean(self):
        data = super().clean()
        if data.get("least") and data.get("most") and data["most"] < data["least"]:
            self.add_error("most", _("This is shorter than the time above."))
        return data


class SessionTimeForm(_Step):
    duration = DurationField(initial=60, label=_("How long does it take each time?"))
    people = forms.IntegerField(
        min_value=1,
        max_value=1000,
        initial=1,
        label=_("How many people can come at the same time?"),
        help_text=_("For example 1 for a haircut, or 10 for a class. They share the price."),
        error_messages={"invalid": _("Please write a number."), "required": _("Please write a number.")},
    )
    a_week = forms.IntegerField(
        min_value=1,
        max_value=100,
        required=False,
        label=_("How often a week can you do it at most?"),
        error_messages={"invalid": _("Please write a number.")},
    )


class ProductTimeForm(_Step):
    go = forms.DecimalField(
        min_value=Decimal("0.0001"),
        max_digits=14,
        decimal_places=4,
        label=_("How many do you make in one go?"),
        help_text=_("For example 20, if 20 loaves of bread go into the oven together."),
        error_messages={"invalid": _("Please write a number."), "required": _("Please write a number.")},
    )
    work = DurationField(
        most=100 * 60,
        label=_("How long do you work for one go?"),
        help_text=_("All people together. Do not count the time in which nobody does anything."),
    )
    days = forms.IntegerField(
        min_value=0,
        max_value=3650,
        initial=1,
        label=_("After how many days are they ready?"),
        help_text=_("For example 0 if they are ready on the same day."),
        error_messages={"invalid": _("Please write a number."), "required": _("Please write a number.")},
    )
    setup = DurationField(
        least=0,
        required=False,
        label=_("How long do you get things ready before each go?"),
        help_text=_("For example the time to heat the oven."),
    )
    least_go = forms.DecimalField(
        min_value=Decimal("0.0001"),
        max_digits=14,
        decimal_places=4,
        required=False,
        label=_("For how many would you start at least?"),
        help_text=_("Leave it empty if you only start for a whole go."),
        error_messages={"invalid": _("Please write a number.")},
    )

    def clean(self):
        data = super().clean()
        if data.get("least_go") and data.get("go") and data["least_go"] > data["go"]:
            self.add_error("least_go", _("This is more than you make in one go."))
        return data


class NeedForm(forms.Form):
    """One needed thing: what is it, where does it come from, and only if it is not there: how often, how much and
    what it costs. The same questions here and on the page of an offer that exists."""

    name = forms.CharField(
        max_length=120,
        label=_("What is it?"),
        help_text=_("One thing at a time."),
        error_messages={"required": _("Please write what it is.")},
    )
    source = forms.ChoiceField(
        choices=[
            ("own_free", _("I have it\nIt costs nothing. For example your car, your computer or your own tools.")),
            ("buy_outside", _("It has to be bought in a shop\nThe shared euros of all members pay for it.")),
            ("unicorn", _("Somebody in Unicorn makes it\nWe ask them for it when somebody orders from you.")),
        ],
        widget=forms.RadioSelect,
        label=_("Where do you get it?"),
        error_messages={"required": _("Please choose one.")},
    )
    price = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_digits=10,
        decimal_places=2,
        required=False,
        label=_("What does one cost in the shop?"),
        help_text=_("About: one piece, one kilogram or one litre, as you have written above. You can change it later."),
        error_messages={"invalid": _("Please write the price as a number, for example 4.50.")},
    )
    often = forms.ChoiceField(
        widget=forms.RadioSelect, required=False, initial="each", label=_("How often do you need a new one?")
    )
    lasts_for = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_digits=11,
        decimal_places=2,
        required=False,
        error_messages={"invalid": _("Please write a number, for example 20.")},
    )
    quantity = forms.DecimalField(
        min_value=Decimal("0.0001"),
        max_digits=14,
        decimal_places=4,
        required=False,
        initial=1,
        label=_("How much of it do you need?"),
        error_messages={"invalid": _("Please write a number, for example 1 or 0.5.")},
    )
    uom = forms.ChoiceField(required=False, initial="pc", label=_("Counted in"))

    WORK = {  # what the work is counted in, in the words of the questions
        "job": (
            _("For about how many jobs?"),
            _(
                "Your best guess, for example 20. How many jobs does one last, or how many do you expect in a month or "
                "a year? Unicorn counts along and tells you if it was very different."
            ),
        ),
        "session": (
            _("For about how many times?"),
            _(
                "Your best guess, for example 20. How many times does one last, or how often do you expect to do it in "
                "a month or a year? Unicorn counts along and tells you if it was very different."
            ),
        ),
        "batch": (
            _("For about how many goes?"),
            _(
                "Your best guess, for example 20. How many goes does one last, or how many do you expect in a month or "
                "a year? Unicorn counts along and tells you if it was very different."
            ),
        ),
    }

    def __init__(self, *args, counted_in, need=None, workers=(), **kwargs):
        """`counted_in`: job, session or batch. `need`: the row to change. `workers`: who can bring a free thing."""
        self.counted_in = counted_in
        if need:
            kwargs.setdefault("initial", {}).update(_initial_of(need, counted_in))
        super().__init__(*args, **kwargs)
        self.fields["often"].choices = [
            ("each", _("Every time\nFor example a bin bag.")),
            *([("hour", _("For every hour of work\nFor example petrol for a mower."))] if counted_in == "job" else []),
            ("lasting", _("One lasts for several times, until it is finished\nFor example a brush or a saw.")),
            ("month", _("Once a month\nFor example a phone plan.")),
            ("year", _("Once a year\nFor example an insurance.")),
        ]
        self.fields["lasts_for"].label, self.fields["lasts_for"].help_text = self.WORK[counted_in]
        self.fields["uom"].choices = [*measures(), ("h", _("hour")), ("service", _("time (a service)"))]
        if len(workers) > 1:
            self.fields["provided_by"] = forms.ChoiceField(
                choices=[(str(w.pk), w.display_name) for w in workers], required=False, label=_("Who has it?")
            )

    def clean(self):
        data = super().clean()
        source, often = data.get("source"), data.get("often") or "each"
        if source == "own_free" or not source:
            return data
        if source == "buy_outside" and not data.get("price") and "price" not in self.errors:
            self.add_error("price", _("Please write what it costs, about."))
        if often in ("lasting", "month", "year") and not data.get("lasts_for") and "lasts_for" not in self.errors:
            self.add_error("lasts_for", _("Please make a guess, for example 20."))
        if source == "unicorn" and data.get("name"):
            self._find(data)
        return data

    def _find(self, data):
        """Something made in Unicorn has to be there under this name, and it is counted the way its maker counts it."""
        found = offering.made_here(data["name"])
        if not found:
            self.add_error(
                "source",
                _("Nobody in Unicorn makes this now. Has it perhaps another name? Otherwise it has to be bought."),
            )
        elif data.get("uom") not in [i.uom_id for i in found]:
            item = found[0]
            if data.get("quantity") in (None, Decimal(1)):
                data["uom"] = item.uom_id
                return
            self.add_error(
                "quantity",
                _("%(what)s is counted in %(uom)s. Please write how much you need of that.")
                % {"what": item.name, "uom": item.uom.name},
            )
            if self.is_bound:
                self.data = {**self.data.dict(), "uom": item.uom_id}

    def row(self) -> dict:
        """The needed thing as it is kept: only what matters for its source."""
        data = self.cleaned_data
        row = {"name": data["name"].strip(), "source": data["source"], "uom": "pc", "quantity": "1", "rhythm": ""}
        row["per_job"] = self.counted_in == "job"
        if data["source"] == "own_free":
            if data.get("provided_by"):
                row["provided_by"] = int(data["provided_by"])
            return row
        often = data.get("often") or "each"
        row["quantity"] = str(data.get("quantity") or 1)
        row["uom"] = data.get("uom") or "pc"
        row["per_job"] = self.counted_in == "job" and often != "hour"
        if often in dict(OfferInput.RHYTHMS):
            row["rhythm"] = often
            row["lasts_for"] = str(data["lasts_for"])
        if data["source"] == "buy_outside":
            row["price"] = str(data["price"])
        return row


def _initial_of(need, counted_in) -> dict:
    initial = {k: v for k, v in need.items() if v not in (None, "")}
    by_hour = counted_in == "job" and not need.get("per_job", True)
    initial["often"] = need.get("rhythm") or ("hour" if by_hour else "each")
    return initial


class LastForm(forms.Form):
    """Two questions about a new workplace, before publishing. The law asks for the first one (HF-17); the second is
    never required, and people see the answer."""

    licence = forms.ChoiceField(
        required=False,
        label=_("Does the law ask for a licence for this work?"),
        help_text=_(
            "For most work it does not. It does for example for medicine, for selling food or for electricity."
        ),
    )
    insured = forms.ChoiceField(
        choices=[("no", _("No")), ("yes", _("Yes"))],
        widget=forms.RadioSelect,
        initial="no",
        required=False,
        label=_("Are you insured if something breaks or somebody gets hurt?"),
        help_text=_("You do not have to be. People see your answer next to your offer."),
    )

    def __init__(self, *args, **kwargs):
        from apps.members.models import Licence

        super().__init__(*args, **kwargs)
        self.fields["licence"].choices = [("", _("No")), *Licence.KINDS]
