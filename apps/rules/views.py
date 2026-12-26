from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from . import words
from .hard_frame import RULES
from .models import Parameter


def _sections(q=""):
    """The rules that can change, in their places, each with its value in words. `q`: only those with these words."""
    who = {}
    sections = [{"title": str(title), "rows": []} for title, _keys in words.SECTIONS]
    asked = q.lower().split()
    for p in Parameter.objects.all():
        place = next((i for i, (_t, keys) in enumerate(words.SECTIONS) if p.key.startswith(keys)), -1)
        name, more = words.name(p), words.more(p)
        text = f"{name} {more} {sections[place]['title']} {p.key} {p.help}".lower()
        if all(word in text for word in asked):
            who.setdefault(p.tier, words.who_decides(p.tier))
            sections[place]["rows"].append({"rule": p, "name": name, "now": words.show(p, p.value), "who": who[p.tier]})
    return [s for s in sections if s["rows"]]


def index(request):
    q = request.GET.get("q", "").strip()
    basic = [(r, *words.BASIC.get(r.id, (r.title, r.text))) for r in RULES]
    return render(request, "rules/index.html", {"basic": [] if q else basic, "sections": _sections(q), "q": q})


def _changes(rule):
    """How it changed, newest first; the first one is the value of the file with which Unicorn started."""
    rows = []
    for c in rule.changes.all():
        start = c.decided_by == "defaults-file"
        rows.append(
            {
                "change": c,
                "start": start,
                "old": words.show(rule, c.old_value),
                "new": words.show(rule, c.new_value),
                "topic": c.decided_by if c.decided_by.startswith("T-") else "",
            }
        )
    return rows


def _about(rule):
    return {
        "rule": rule,
        "name": words.name(rule),
        "more": words.more(rule),
        "now": words.show(rule, rule.value),
        "limits": words.limits(rule),
        "options": words.choices(rule),
        "who": words.who_decides(rule.tier),
        "how": words.how_it_changes(rule.tier),
        "is_basic": rule.tier == "hard",
    }


def history(request, key):
    rule = get_object_or_404(Parameter, key=key)
    return render(request, "rules/history.html", {**_about(rule), "changes": _changes(rule)})


@login_required
def propose(request, key):
    """Suggest a new value for one rule. It goes to those who decide about this rule (its tier, HF-16)."""
    from apps.plan import apply
    from apps.plan import services as plan
    from apps.tickets import services as ticket_services

    rule = get_object_or_404(Parameter, key=key)
    plan_open = rule.tier == "plan" and plan.proposals_open()
    if request.method == "POST":
        into = request.POST.get("into") or ("plan_proposal" if plan_open else "referendum_request")
        try:
            ticket = ticket_services.suggest_change(
                request.member, key, words.read(rule, request.POST), request.POST.get("reason", ""), into=into
            )
        except ticket_services.TicketError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, _("Thank you. Your suggestion is here now, and others can say what they think."))
            return redirect("tickets:detail", number=ticket.number)
    data = {
        "typed": request.POST or None,
        "in_plan": rule.tier == "plan",
        "plan_open": plan_open,
        "plan_days": plan.suggestion_days(),
        "at_once": rule.tier == "plan" and apply.can_change_at_once(request.member),
    }
    return render(request, "rules/propose.html", {**_about(rule), **data})
