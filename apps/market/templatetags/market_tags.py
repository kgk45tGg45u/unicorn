from django import template

from apps.market import services

register = template.Library()


@register.inclusion_tag("market/_reviews.html", takes_context=True)
def offer_reviews(context, offer):
    """The average stars and the latest 10 reviews of an offer. The unit's council also gets a link to all of them."""
    request = context.get("request")
    member = getattr(request, "member", None)
    average, count = services.review_summary(offer)
    from apps.units import services as unit_services

    return {
        "offer": offer,
        "average": average,
        "count": count,
        "reviews": services.latest_reviews(offer),
        "is_council": bool(member) and unit_services.is_council_member(member, offer.unit),
    }


@register.inclusion_tag("market/_order_box.html", takes_context=True)
def offer_order_box(context, offer):
    """The order form of a product, or the booking calendar of a service."""
    request = context.get("request")
    member = getattr(request, "member", None)
    from apps.market.forms import JobForm, OrderForm
    from apps.units import services as unit_services

    works_here = bool(member) and unit_services.is_worker(member, offer.unit)
    form = getattr(request, "order_form", None)  # it came back with something to put right
    box = {
        "offer": offer,
        "member": member,
        "orderable": offer.status == "active" and offer.unit.status in ("trial", "open"),
        "priced": offer.values_computed_at is not None,
        "can_buy": bool(member) and services.can_buy(member) and not (offer.is_job and works_here),
        "works_here": works_here and offer.is_job,
        "free": offer.unit.kind == "social",
        "form": form,
        "request": request,
    }
    if offer.is_job and offer.booking_mode == "free_time":
        from apps.market import hourly

        box["free_times"] = hourly.open_free_times(offer)
        for free in box["free_times"]:
            again = form is not None and getattr(form, "free_pk", None) == free.pk
            free.form = form if again else JobForm(offer=offer, free=free, auto_id=f"id_{free.pk}_%s")
            free.open = again or (form is None and free is box["free_times"][0])
    elif offer.is_job:
        box["form"] = form or JobForm(offer=offer)
        box["today"] = services.today().isoformat()
    elif offer.is_service:
        box["slots"] = services.open_slots(offer)
    else:
        from apps.logistics import services as logistics

        box["expected"] = services.expected_date(offer)
        box["form"] = form or OrderForm(offer=offer, member=member, points=logistics.points_for(offer.unit))
    return box


@register.filter
def qty(value):
    """A quantity without trailing zeros: 1.2000 becomes 1.2 and 2.0000 becomes 2."""
    from decimal import Decimal

    try:
        return format(Decimal(str(value)).normalize(), "f")
    except Exception:
        return value


@register.filter
def hours(minutes):
    """Minutes as hours without trailing zeros: 90 becomes 1.5, 120 becomes 2."""
    from decimal import Decimal

    try:
        return format((Decimal(int(minutes)) / 60).quantize(Decimal("0.01")).normalize(), "f")
    except (TypeError, ValueError):
        return minutes


@register.simple_tag
def first_try(job) -> dict:
    """The day and the time a customer wished for, as a first answer to "When will you do it?"."""
    clocks = {"morning": "09:00", "afternoon": "14:00", "evening": "18:00"}
    late = job.wished_date is not None and job.wished_date < services.today()
    return {
        "key": f"job-{job.pk}",
        "other": f"job-{job.pk}-other",
        "day": job.wished_date.isoformat() if job.wished_date and not late else "",
        "clock": clocks.get(job.wished_time, ""),
    }


@register.inclusion_tag("market/_waiting_box.html", takes_context=True)
def waiting_list_box(context, item):
    """'Tell me when it is available', offered when no offer can deliver within 30 days."""
    from apps.market import needs
    from apps.market.models import WaitingListEntry

    request = context.get("request")
    member = getattr(request, "member", None)
    entry = (
        WaitingListEntry.objects.filter(member=member, item=item, fulfilled_at__isnull=True).first() if member else None
    )
    return {
        "item": item,
        "member": member,
        "show": item.status != "retired" and not needs.deliverable(item),
        "entry": entry,
        "can_buy": bool(member) and services.can_buy(member),
        "request": request,
    }
