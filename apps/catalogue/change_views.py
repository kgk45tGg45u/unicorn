"""Changing an offer that exists, and taking it out of the market (owner, 2026-12-25, P15.T36)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from . import offer_forms as forms
from . import offering, services
from .offering import HOW, TIME
from .views import _editable_offer

WORDS = "words"


def _context(offer) -> dict:
    return {
        "offer": offer,
        "a": offering.answers_of(offer),
        "free": offer.unit.kind == "social",
        "in_market": services.in_market(offer),
    }


@login_required
@require_safe
def offer_change(request, pk):
    """All answers about an offer, each with "Change", its price, and the way out of the market and back."""
    offer = _editable_offer(request, pk)
    context = _context(offer)
    context.update(
        rows=offer.inputs.select_related("item"),
        price=services.preview(offer),
        problems=services.validate_recipe(offer),
    )
    return render(request, "catalogue/offer/change.html", context)


def _form(offer, part, data):
    answers = offering.answers_of(offer)
    if part == WORDS:
        return forms.WordsForm(data, answers=answers)
    if part == TIME:
        if not offer.is_service:
            return forms.ProductTimeForm(data, answers=answers)
        return (forms.JobTimeForm if offer.is_job else forms.SessionTimeForm)(data, answers=answers)
    if part == HOW and offer.is_service:  # what a product is counted in belongs to the item: nothing to change
        form = forms.HowForm(data, answers=answers, item=offer.item)
        if not offer.is_job:  # dates stay dates: an hour is another item
            del form.fields["booking"]
        return form
    raise Http404


@login_required
def offer_change_part(request, pk, part):
    offer = _editable_offer(request, pk)
    form = _form(offer, part, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        size = offer.batch_size
        try:
            offer = offering.change(request.member, offer, form.answers())
        except services.CatalogueError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _said(offer, part, size))
            return redirect("catalogue:offer_change", pk=pk)
    context = {**_context(offer), "part": part, "form": form}
    if part == TIME and not offer.is_service:
        context["measure"] = offering.measure_words(context["a"])
    context["measured"] = offer.measured_hours_per_unit is not None and not offer.is_job
    return render(request, "catalogue/offer/change_part.html", context)


def _said(offer, part, size) -> str:
    if part == WORDS or not services.in_market(offer):
        text = _("It is changed.")
    else:
        text = _("It is changed. The new price is there in a few minutes. What people have ordered keeps its price.")
    if offer.batch_size != size and offer.inputs.exists():
        text += " " + _("Please look at what you need, too: those amounts are for one go.")
    return text


@login_required
def offer_take_out(request, pk):
    """Take it out of the market: what that means, then the button."""
    from apps.market import agreed

    offer = _editable_offer(request, pk)
    if request.method == "POST":
        try:
            services.take_out(request.member, offer)
        except services.CatalogueError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, _("It is out of the market. You can put it back whenever you like."))
        return redirect("catalogue:offer_change", pk=pk)
    if not services.in_market(offer):
        return redirect("catalogue:offer_change", pk=pk)
    needed_by = sorted({row.offer.unit.name for row in services.who_needs(offer)})
    return render(
        request,
        "catalogue/offer/take_out.html",
        {"offer": offer, "still_open": agreed.still_open(offer), "needed_by": needed_by},
    )
