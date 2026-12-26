"""Comments and the ranked vote (docs/05 section 8, P11.T06)."""

from decimal import Decimal

from django.db import transaction
from django.utils.translation import gettext as _

from apps.core import audit
from apps.core.words import euros, on_day, plain
from apps.rules import words
from apps.rules.services import get_param

from . import calendar, engine, services
from .models import PlanComment


def comment(variant, member, body):
    from apps.members import services as member_services

    if not member_services.is_verified(member):  # HF-13
        raise services.PlanError(_("Only members can write here. You can do it as soon as you are one."))
    if variant.period.status != "comments" and not (variant.period.status == "drafting" and variant.submitted):
        raise services.PlanError(_("Nobody can write about this plan at the moment."))
    if not (body or "").strip():
        raise services.PlanError(_("Please write what you think."))
    return PlanComment.objects.create(variant=variant, member=member, body=body.strip())


def differences(variant) -> list[str]:
    """What changes against the plan that runs now (or against today's defaults)."""
    from apps.rules.models import Parameter

    rules = {p.key: p for p in Parameter.objects.filter(key__in=list(variant.parameters))}
    return [
        _("%(name)s: %(new)s instead of %(old)s")
        % {"name": words.name(rules[k]), "old": words.show(rules[k], rules[k].value), "new": words.show(rules[k], v)}
        for k, v in sorted(variant.parameters.items())
        if k in rules and rules[k].value != v
    ]


def tax_of(variant) -> str:
    """The tax that this plan leads to, in percent: "21.5"."""
    result = variant.engine_check or engine.check_variant(variant)
    return plain((Decimal(result["implied_tax"]) * 100).quantize(Decimal("0.1")))


def _hours_and_euros(line) -> str:
    parts = [_("%(n)s hours") % {"n": plain(line.hours)}] if line.hours else []
    return ", ".join([*parts, *([euros(line.eur)] if line.eur else [])])


def brief_for(variant) -> str:
    """One plan in a few lines, for everybody who chooses between the plans."""
    top = [line for line in variant.budget_lines.order_by("-eur", "-hours")[:5] if line.hours or line.eur]
    lists = [
        (_("Most work and euros go to: %(what)s."), [_named(line) for line in top]),
        (_("It buys or builds: %(what)s."), [i.title for i in variant.investments.all()]),
        (_("It wants more of: %(what)s."), [f.text for f in variant.focus_items.all()]),
        (_("It stops: %(what)s."), [c.what for c in variant.closures.all()]),
        (_("What it changes: %(what)s."), differences(variant)),
    ]
    note = (variant.forecast.note or _("somebody has worked it out")) if variant.forecast_id else ""
    lines = [
        _("“%(name)s”") % {"name": variant.name},
        variant.summary_md.strip(),
        _("The tax would be about %(tax)s%%.") % {"tax": tax_of(variant)},
        *(text % {"what": "; ".join(rows)} for text, rows in lists if rows),
        _("What would happen then: %(what)s.") % {"what": note.rstrip(".") or _("nobody has worked it out yet")},
    ]
    return "\n".join(line for line in lines if line)


def _named(line) -> str:
    name = f"{line.get_category_display()} {line.trade_code}".strip()
    return _("%(name)s (%(how_much)s)") % {"name": name, "how_much": _hours_and_euros(line)}


def start_vote(period, on=None):
    """On `vote_open`: a ranked vote of all members (instant runoff) on the submitted variants."""
    from apps.tickets import services as ticket_services
    from apps.votes import services as vote_services

    on = on or services.today()
    variants = list(period.variants.filter(submitted=True))
    if not variants:
        # the vote is repeated with the same plans after a failed quorum
        raise services.PlanError(_("There is no finished plan to vote on."))
    with transaction.atomic():
        ticket = ticket_services.create_ticket(
            "plan_adoption",
            None,
            _("Which plan do we want for %(year)s?") % {"year": period.years},
            body=_("Put the plans in order, the best one first. The plan that is chosen starts on %(day)s.")
            % {"day": on_day(period.starts_on)},
            brief="\n\n".join(brief_for(v) for v in variants),
            action_payload={"period": period.pk},
            open_now=False,
        )
        days = max((calendar.on("vote_close", on.year) - calendar.on("vote_open", on.year)).days + 1, 1)
        referendum = vote_services.schedule_referendum(
            ticket,
            ticket.title,
            method=get_param("plan.vote_method"),
            options=[v.name for v in variants],
            days=days,
            quorum=get_param("governance.referendum.quorum"),
        )
        period.status, period.referendum = "voting", referendum
        period.save(update_fields=["status", "referendum"])
        audit.record("system", "plan.vote_scheduled", period, variants=len(variants))
        return referendum
