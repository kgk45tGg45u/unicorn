"""The field for a new value of a rule: a number with its unit, a choice, a day of the year or a list (P15.T35)."""

from django import template
from django.utils.dates import MONTHS

from apps.rules import words

register = template.Library()


@register.inclusion_tag("rules/_value.html")
def rule_value(rule, label="", typed=None, value=None):
    """`value`: what the rule says now, or in a plan. `typed`: the answer of the last try (a QueryDict)."""
    value = rule.value if value is None else value
    share = words.kind(rule) in words.SHARES
    now = words.plain(words.decimal(value) * 100) if share else value
    day = words.month_day(value) if words.kind(rule) == "date" else None
    typed = typed or {}
    chosen = str(typed.get("new_value", now)).lower() if rule.type == "bool" else typed.get("new_value", now)
    return {
        "rule": rule,
        "label": label,
        "share": share,
        "number": rule.type in ("decimal", "int"),
        "now": typed.get("percent" if share else "new_value", now),
        "unit": words.after_field(rule),
        "limits": words.limits(rule),
        "options": [(v, w, str(v) == str(chosen)) for v, w in words.choices(rule)]
        or (
            [(v, words.show(rule, v == "true"), v == chosen) for v in ("true", "false")] if rule.type == "bool" else []
        ),
        "day": typed.get("day", day.day) if day else "",
        "month": str(typed.get("month", day.month)) if day else "",
        "months": [(str(n), m) for n, m in MONTHS.items()],
        "lines": typed.get("lines", "\n".join(map(str, value))) if isinstance(value, list) else "",
    }


@register.filter
def rule_name(rule):
    return words.name(rule)
