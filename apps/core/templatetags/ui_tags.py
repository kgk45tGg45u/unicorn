"""Small helpers for the pages: pictures, one way to draw a question, times in plain words (P15.T31)."""

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django import template
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.core import places
from apps.core.fields import HoursMinutes

register = template.Library()


# --- Pictures. They only decorate: the words beside them say the same, so screen readers skip them. ---


@register.simple_tag
def icon(name, css=""):
    return format_html(
        '<svg class="icon {}" aria-hidden="true" focusable="false"><use href="{}#i-{}"></use></svg>',
        css,
        static("img/pictures.svg"),
        name,
    )


@register.simple_tag
def picture(name, css=""):
    return format_html(
        '<svg class="picture {}" aria-hidden="true" focusable="false"><use href="{}#p-{}"></use></svg>',
        css,
        static("img/pictures.svg"),
        name,
    )


# --- The places ---


def _logged_in(request) -> bool:
    user = getattr(request, "user", None)
    return user is not None and user.is_authenticated


def _place_here(context) -> str:
    """The place of this page: what the view says (`place`), or what its address says."""
    request = context.get("request")
    place = context.get("place") or places.place_of(getattr(request, "resolver_match", None))
    return place if _logged_in(request) else places.for_visitor(place)


@register.inclusion_tag("partials/places.html", takes_context=True)
def place_menu(context):
    request = context.get("request")
    here = _place_here(context)
    if _logged_in(request):
        rows = [(name, reverse(url), pic, place == here) for place, (name, url, pic) in places.PLACES.items()]
    else:
        rows = [
            (places.PLACES[p][0], reverse(places.PLACES[p][1]), places.PLACES[p][2], p == here)
            for p in (places.HOME, places.MARKET, places.DECIDE)
        ]
        rows.append((_("Log in"), reverse("account_login"), "me", False))
    return {"rows": rows}


@register.inclusion_tag("partials/back.html", takes_context=True)
def back_link(context):
    """ "‹ Market" above every page that is one step behind one of the places."""
    match = getattr(context.get("request"), "resolver_match", None)
    place = _place_here(context)
    if match is None or not place or match.view_name == places.PLACES[place][1]:
        return {}
    title, name, _icon = places.PLACES[place]
    return {"title": title, "url": reverse(name)}


@register.inclusion_tag("partials/pages.html", takes_context=True)
def place_pages(context, place, main=None):
    """The pages behind a place, each with its line that explains it. `main`: only the main ones, or only the rest."""
    member = getattr(context.get("request"), "member", None)
    return {"pages": places.pages_for(member, place, main)}


@register.inclusion_tag("partials/links.html", takes_context=True)
def place_links(context, place):
    """The main pages of a place as small links in a row, for the top of a page that has something else to show."""
    member = getattr(context.get("request"), "member", None)
    return {"pages": places.pages_for(member, place, True)}


# --- One question ---


@register.inclusion_tag("partials/field.html")
def ask(bound, css="", show_if="", unit="", example="", label="", hint="", mode="", quiet=False, needed=False):
    """One field: a large label, the hint in simple words, the problem if there is one, then the field itself.

    `show_if`: "source=buy_outside" shows it only for that answer (static/js/unicorn.js; without scripts it is always
    there). `unit`: a word after the field ("euros"). Choices become cards; a choice may have a second line after a
    line break. `label` and `hint` replace the field's own words. `mode`: the keyboard a phone shows ("numeric").
    `quiet`: the page's title asks the question already, so the label is only read out. `needed`: the form asks for it
    only in some cases, and this is one of them, so the page does not say that it can stay empty.
    """
    widget = bound.field.widget
    kind = getattr(widget, "input_type", "")
    many = kind == "radio" or (kind == "checkbox" and hasattr(widget, "choices"))
    grouped = getattr(widget, "is_group", False)  # several small fields for one answer, such as a day
    hint = hint or bound.help_text
    described = " ".join(
        i
        for i in (
            f"hint-{bound.id_for_label or bound.name}" if hint or example else "",
            f"problem-{bound.id_for_label or bound.name}" if bound.errors else "",
        )
        if i
    )
    data = {
        "field": bound,
        "key": bound.id_for_label or bound.name,
        "label": label or bound.label,
        "hint": hint,
        "many": many,
        "set": many or grouped,  # drawn with a legend, because it has more than one field
        "single": kind == "checkbox" and not many,
        "show_if": show_if,
        "unit": unit,
        "example": example,
        "css": css,
        "quiet": quiet,
        "optional": not (needed or bound.field.required),
    }
    attrs = {"aria-describedby": described} if described else {}
    if mode:
        attrs["inputmode"] = mode
    if "placeholder" in widget.attrs:  # the label says it, and grey words in a field look as if it was filled in
        attrs["placeholder"] = ""
    data["described"] = described
    if many:
        chosen = [str(v) for v in (bound.value() if isinstance(bound.value(), list | tuple) else [bound.value()])]
        data["choices"] = []
        for i, choice in enumerate(bound):
            title, _sep, line = str(choice.choice_label).partition("\n")
            value = str(choice.data["value"])
            data["choices"].append(
                {
                    "id": f"{data['key']}_{i}",
                    "value": value,
                    "title": title,
                    "line": line,
                    "on": value in chosen,
                    "picture": getattr(bound.field, "pictures", {}).get(value, ""),
                }
            )
        data["type"] = kind
    elif grouped:
        data["input"] = bound.as_widget()
    elif data["single"]:
        data["input"] = bound.as_widget(attrs={"class": "form-check-input", **attrs})
    else:
        base = "form-select" if hasattr(widget, "choices") else "form-control"
        data["input"] = bound.as_widget(attrs={"class": f"{base} {css}".strip(), **attrs})
    return data


@register.simple_tag
def how_long(key, minutes=None, name="time"):
    """The two small fields for a length of time, in hours and quarter hours, for a page without a Django form."""
    return HoursMinutes(step=15).render(name, minutes, {"id": f"{key}-{name}"})


@register.inclusion_tag("partials/steps.html")
def steps(now, total):
    """ "Step 2 of 6", with a bar."""
    return {"now": now, "total": total, "all": [(i < now, i == now) for i in range(1, total + 1)]}


# --- Hours and days in plain words ---


NARROW = "\u00a0"  # a space that keeps a number and its word on one line


def _parts(minutes):
    minutes = int(minutes or 0)
    return minutes // 60, minutes % 60


@register.filter
def hm(minutes):
    """150 becomes "2 h 30 min", with spaces that never break a line."""
    try:
        h, m = _parts(minutes)
    except (TypeError, ValueError):
        return minutes
    if h and m:
        text = _("%(h)s h %(m)s min") % {"h": h, "m": m}
    else:
        text = _("%(h)s h") % {"h": h} if h else _("%(m)s min") % {"m": m}
    return text.replace(" ", NARROW)


@register.filter
def long_hm(minutes):
    """150 becomes "2 hours 30 minutes"."""
    try:
        h, m = _parts(minutes)
    except (TypeError, ValueError):
        return minutes
    words = []
    if h or not m:
        words.append(ngettext("%(n)s hour", "%(n)s hours", h) % {"n": h})
    if m:
        words.append(ngettext("%(n)s minute", "%(n)s minutes", m) % {"n": m})
    return " ".join(words)


def _decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)


@register.filter
def uniq(amount):
    """An amount without needless zeros: 3.2500 becomes 3.25, 2.0000 becomes 2, 0.1425 becomes 0.14."""
    value = _decimal(amount)
    value = value.quantize(Decimal("0.01")) if abs(value) >= Decimal("0.01") or value == 0 else value
    return format(value.normalize(), "f") if value else "0"


@register.filter
def day(value):
    """A day as people say it: "today", "tomorrow", "Fri 25 Dec", and with the year when it is another one."""
    if not value:
        return ""
    when = timezone.localtime(value).date() if isinstance(value, datetime) else value
    today = timezone.localdate()
    if when == today:
        return _("today")
    if when == today + timedelta(days=1):
        return _("tomorrow")
    if when == today - timedelta(days=1):
        return _("yesterday")
    return date_format(when, "D j M" if when.year == today.year else "D j M Y")


@register.filter
def daytime(value):
    """ "tomorrow, 10:00"."""
    if not value:
        return ""
    return f"{day(value)}, {timezone.localtime(value):%H:%M}"
