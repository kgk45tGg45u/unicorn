from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import services
from .models import Item, Offer, OfferInput, OfferTool, ValueRun


def item_page(request, pk):
    item = get_object_or_404(Item, pk=pk)
    offers = item.offers.filter(status="active").select_related("unit").order_by("unit__name", "pk")
    return render(request, "catalogue/item.html", {"item": item, "offers": offers})


def item_search(request):
    """HTMX endpoint: the items whose name fits what is typed, as buttons that fill in the name ("Offer my work" and
    the needed things of an offer)."""
    text = request.GET.get("q") or request.GET.get("name", "")
    kind = request.GET.get("kind")  # only sent by the question "What do you want to offer?"
    kinds = ("product",) if kind == "product" else ("service",) if kind else ("service", "product")
    items = [i for i in services.find_items(text) if i.kind in kinds]
    made = set(Offer.objects.filter(item__in=items, status="active").values_list("item_id", flat=True))
    for item in items:
        item.made_here = item.pk in made
    typed = text.strip().casefold()  # the same words once more only help if somebody makes it
    items = [i for i in items if i.made_here or i.name.casefold() != typed]
    return render(request, "catalogue/_item_results.html", {"items": items[:8], "offering": bool(kind)})


# --- Creating an offer and editing its recipe ---


def _editable_offer(request, pk):
    from apps.units import services as unit_services

    offer = get_object_or_404(Offer.objects.select_related("unit", "item"), pk=pk)
    if not unit_services.can_edit_unit(request.member, offer.unit):
        raise PermissionDenied
    return offer


def _need_form(request, offer, data=None, row=None):
    from apps.units import services as unit_services

    from . import offering
    from .offer_forms import NeedForm

    return NeedForm(
        data,
        counted_in="job" if offer.is_job else "session" if offer.is_service else "batch",
        need=offering.need_of(row) if row is not None else {"name": "", "provided_by": request.member.pk},
        workers=[w.member for w in unit_services.workers(offer.unit)],
    )


def _recipe_page(request, offer, form, row=None):
    from apps.units import services as unit_services

    rows = list(offer.inputs.select_related("item", "item__uom", "provided_by"))
    return render(
        request,
        "catalogue/recipe_editor.html",
        {
            "offer": offer,
            "form": form,
            "row": row,  # the thing that is being changed
            "rows": rows,
            "adding": row is not None or form.is_bound or request.GET.get("add"),
            "tools": offer.tools.select_related("tool_item"),
            "problems": services.validate_recipe(offer),
            "price": services.preview(offer),
            "free": offer.unit.kind == "social",
            "switchable": {r.pk for r in rows if services.can_switch(r)},
            "workers": [w.member for w in unit_services.workers(offer.unit)],
        },
    )


@login_required
def recipe_editor(request, pk):
    """What an offer needs, with the same questions as in "Offer my work" (P15.T33)."""
    offer = _editable_offer(request, pk)
    change = request.GET.get("change", "")
    row = offer.inputs.select_related("item").filter(pk=change).first() if change.isdigit() else None
    return _recipe_page(request, offer, _need_form(request, offer, row=row), row)


def _keep_need(request, offer, row=None):
    from . import offering

    form = _need_form(request, offer, request.POST, row)
    if form.is_valid():
        try:
            if row is None:
                offering.add_to(request.member, offer, form.row())
            else:
                offering.change_row(request.member, row, form.row())
        except services.CatalogueError as e:
            form.add_error(None, str(e))
        else:
            return redirect(reverse("catalogue:recipe", args=[offer.pk]) + "#list")
    return _recipe_page(request, offer, form, row)


@login_required
@require_POST
def recipe_add_input(request, pk):
    return _keep_need(request, _editable_offer(request, pk))


@login_required
@require_POST
def change_input(request, pk):
    """Change a thing an offer needs: how much, how often, for how much work, or its price in a shop (P15.T29)."""
    row = get_object_or_404(OfferInput.objects.select_related("item", "offer__item", "offer__unit"), pk=pk)
    return _keep_need(request, _editable_offer(request, row.offer_id), row)


@login_required
@require_POST
def recipe_remove(request, pk, kind, row_pk):
    offer = _editable_offer(request, pk)
    if kind == "input":
        services.remove_input(request.member, get_object_or_404(OfferInput, pk=row_pk, offer=offer))
    else:
        services.remove_tool(request.member, get_object_or_404(OfferTool, pk=row_pk, offer=offer))
    return redirect("catalogue:recipe", pk=pk)


@login_required
@require_POST
def recipe_add_tool(request, pk):
    from decimal import Decimal, InvalidOperation

    offer = _editable_offer(request, pk)
    p = request.POST
    try:
        extra = {}
        if p.get("source") == "own_free":
            extra["provided_by_id"] = int(p.get("provided_by") or 0) or None
        if p.get("source") == "unicorn_owned":
            extra["value_uniq"] = Decimal(p.get("value_uniq") or "0")
            extra["euro_price"] = Decimal(p.get("euro_price") or "0")
        services.add_tool(
            request.member,
            offer,
            p.get("name", ""),
            p.get("source", ""),
            Decimal(p.get("uses_per_batch") or "0"),
            Decimal(p.get("lifetime_uses") or "0"),
            **extra,
        )
    except (services.CatalogueError, InvalidOperation, ValueError) as e:
        messages.error(request, str(e) if isinstance(e, services.CatalogueError) else _("Please check the numbers."))
    return redirect("catalogue:recipe", pk=pk)


@login_required
@require_POST
def recipe_publish(request, pk):
    offer = _editable_offer(request, pk)
    try:
        offer = services.publish_offer(offer, request.member)
        return redirect("catalogue:offer_done", pk=offer.pk)
    except services.RecipeBlocked as e:
        for m in e.messages:
            messages.error(request, m)
    except services.CatalogueError as e:
        messages.error(request, str(e))
    return redirect("catalogue:recipe", pk=pk)


@login_required
@require_POST
def confirm_free(request, pk):
    row = get_object_or_404(OfferInput, pk=pk)
    try:
        services.confirm_own_free(request.member, row)
        messages.success(request, _("Thank you."))
    except services.CatalogueError as e:
        messages.error(request, str(e))
    return redirect("catalogue:recipe", pk=row.offer_id)


def offer_page(request, pk):
    offer = get_object_or_404(Offer.objects.select_related("unit", "item", "item__uom"), pk=pk)
    member = request.member if request.user.is_authenticated else None
    can_edit = bool(member) and unit_services_can_edit(member, offer.unit)
    if offer.status not in ("active", "value_error", "paused") and not can_edit:
        raise Http404
    return render(
        request,
        "catalogue/offer.html",
        {
            "offer": offer,
            "price": services.price_now(offer),
            "free": offer.unit.kind == "social",
            "inputs": offer.inputs.select_related("item", "item__uom"),
            "tools": offer.tools.select_related("tool_item"),
            "can_edit": can_edit,
            "contacts": _contacts(offer, member),
            "declarations": _declarations(offer),
        },
    )


def _contacts(offer, member):
    from apps.market import conversations

    return conversations.offer_contacts(offer, member)


def _declarations(offer):
    from apps.bodies import consumers

    return consumers.declarations_for(offer)


def unit_services_can_edit(member, unit):
    from apps.units import services as unit_services

    return unit_services.can_edit_unit(member, unit)


# --- Open data: the input-output table (no personal data, HF-14) ---


def io_table(request):
    from django.db.models import Sum

    active = Offer.objects.filter(status="active")
    last = ValueRun.objects.order_by("-started_at").first()
    return render(
        request,
        "catalogue/io_table.html",
        {
            "items": Item.objects.exclude(status__in=["placeholder", "retired"]).count(),
            "placeholders": Item.objects.filter(status="placeholder").count(),
            "offers": active.count(),
            "euro_total": active.aggregate(t=Sum("euro_content"))["t"] or 0,
            "last_run": last.finished_at or last.started_at if last else None,
        },
    )


def _csv(name, header, rows):
    import csv

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{name}.csv"'
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


def io_offers_csv(request):
    rows = (
        (
            o.pk,
            o.unit.slug,
            o.item.name,
            o.item.kind,
            o.item.uom_id,
            o.value_basis,
            o.value_direct,
            o.value_indirect,
            o.value_total,
            o.euro_content,
        )
        for o in Offer.objects.filter(status="active").select_related("unit", "item")
    )
    header = [
        "offer_id",
        "unit",
        "item",
        "kind",
        "uom",
        "basis",
        "direct_hours",
        "indirect_hours",
        "total_hours",
        "euro_content",
    ]
    return _csv("offers", header, rows)


def io_inputs_csv(request):
    rows = (
        (
            r.offer_id,
            r.item.name,
            r.quantity_per_batch,
            r.source,
            r.preferred_supplier_id or "",
            r.rhythm or "each",
            r.lasts_for or "",
            r.counted_in,
        )
        for r in OfferInput.objects.filter(offer__status="active").select_related("item", "offer__item")
    )
    header = ["offer_id", "item", "quantity_per_batch", "source", "preferred_supplier_offer_id"]
    return _csv("inputs", [*header, "rhythm", "lasts_for", "counted_in"], rows)


def io_tools_csv(request):
    rows = (
        (t.offer_id, t.tool_item.name, t.source, t.uses_per_batch, t.lifetime_uses)
        for t in OfferTool.objects.filter(offer__status="active").select_related("tool_item")
    )
    return _csv("tools", ["offer_id", "tool", "source", "uses_per_batch", "lifetime_uses"], rows)


@login_required
def join_forces(request, slug):
    from apps.units.models import Unit

    from .models import JoinForcesSuggestion

    unit = get_object_or_404(Unit, slug=slug)
    if not unit_services_is_worker(request.member, unit):
        raise PermissionDenied
    if request.method == "POST":
        s = get_object_or_404(JoinForcesSuggestion, pk=request.POST.get("suggestion"))
        try:
            if request.POST.get("answer") == "talk":
                services.start_conversation(request.member, s)
                messages.success(
                    request,
                    _("Thank you. The people of both workplaces are asked now whether they want to talk about it."),
                )
            else:
                services.dismiss_suggestion(request.member, s)
        except services.CatalogueError as e:
            messages.error(request, str(e))
        return redirect("catalogue:join_forces", slug=slug)
    rows = []
    for s in services.suggestions_for_unit(unit):
        if s.status == "new" and unit_services_can_decide(request.member, unit):
            s.status = "seen"
            s.save(update_fields=["status"])
        rows.append((s, services.suggestion_text(s)))
    return render(request, "catalogue/join_forces.html", {"unit": unit, "rows": rows})


def unit_services_is_worker(member, unit):
    from apps.units import services as unit_services

    return unit_services.is_worker(member, unit)


def unit_services_can_decide(member, unit):
    from apps.units import services as unit_services

    return unit_services.can_decide_joins(member, unit)


@login_required
@require_POST
def switch_input(request, pk):
    row = get_object_or_404(OfferInput.objects.select_related("offer__unit", "item"), pk=pk)
    try:
        decision = services.switch_input_source(row, "unicorn", request.member)
        if decision is not None:
            messages.info(
                request, _("Your colleagues are asked now. When they say yes, you get it from the other workplace.")
            )
        else:
            messages.success(request, _("Done. You get it from the other workplace now."))
    except services.CatalogueError as e:
        messages.error(request, str(e))
    except unit_services_error() as e:
        messages.error(request, str(e))
    return redirect("catalogue:recipe", pk=row.offer_id)


def unit_services_error():
    from apps.units import services as unit_services

    return unit_services.UnitError
