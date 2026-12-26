from decimal import Decimal, InvalidOperation

from django import template

from apps.catalogue import words

register = template.Library()


@register.filter
def plain(value):
    """A number without needless zeros: 12.5000 becomes 12.5."""
    return words.plain(value)


@register.filter
def amount(value, uom):
    """ "20 pieces", "0.5 litres"."""
    return words.amount(value, uom)


@register.filter
def measure(uom):
    """The word after a field for a number: "pieces"."""
    return words.measure(uom)


@register.filter
def needed(row):
    """How much of a needed thing, and when: "2 for each job"."""
    return words.needed(row)


@register.filter
def euros(value):
    """ "30 euros", "0.50 euros"."""
    return words.euros(value)


@register.filter
def as_minutes(hours):
    """Hours of work as minutes, for the filter `hm`: 0.25 becomes 15."""
    try:
        return int((Decimal(str(hours)) * 60).to_integral_value())
    except (InvalidOperation, ValueError):
        return 0
