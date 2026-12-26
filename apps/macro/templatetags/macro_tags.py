from django import template
from django.utils.translation import gettext_lazy as _

from apps.macro import lights as lights_module
from apps.rules.words import amount

register = template.Library()


@register.inclusion_tag("partials/lights.html")
def show_lights():
    """The signs that can be read now, the worst first; the others stay behind "Show more"."""
    order = ["red", "amber", "green"]
    rows = list(lights_module.latest().values())
    signs = sorted((r for r in rows if r["color"] in order), key=lambda r: order.index(r["color"]))
    return {"signs": signs, "later": [r for r in rows if r["color"] not in order]}


GOALS = {
    "attractive": _("It is good for members"),
    "growing": _("Unicorn grows"),
    "independent": _("We need less from outside"),
    "stable": _("It goes on like that"),
}


@register.inclusion_tag("macro/_forecasts.html")
def show_forecasts(ticket):
    rows = []
    for f in ticket.forecasts.select_related("author", "file"):
        shares = ((10, f.can_live_y10), (20, f.can_live_y20), (30, f.can_live_y30))
        rows.append(
            {
                "forecast": f,
                "goals": [(GOALS[key], ok) for key, ok in f.goals.items() if key in GOALS],
                "shares": [(years, amount("%", share)) for years, share in shares if share is not None],
            }
        )
    return {"rows": rows}
