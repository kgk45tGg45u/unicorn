"""The pages of "Offer my work" (P15.T33): one small step after the other."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST, require_safe

from apps.members.services import is_verified
from apps.units import services as unit_services
from apps.units.models import Unit

from . import offer_forms as forms
from . import offering, services
from .models import Item, Offer
from .offering import HOW, LOOK, NEEDS, STEPS, TIME, WHAT, WHERE


def _step(name):
    return redirect("catalogue:offer_step", step=name)


def _asked_for(request):
    """What the link that led here was about: a wanted item, or the unit from whose page the member comes."""
    pk, slug = (request.GET.get(k) or request.POST.get(k) or "" for k in ("item", "unit"))
    item = Item.objects.filter(pk=pk).exclude(status="retired").first() if pk.isdigit() else None
    return item, Unit.objects.filter(slug=slug).first() if slug else None


def _begin(item, unit):
    """The first question, with the item or the unit of the link in the address: nothing is kept before an answer."""
    words = {k: v for k, v in (("item", item and item.pk), ("unit", unit and unit.slug)) if v}
    return redirect(reverse("catalogue:offer_step", args=[WHAT]) + (f"?{urlencode(words)}" if words else ""))


def _refuse(request):
    """Somebody who cannot offer work: not yet known, or not a member any more."""
    member = request.member
    if member is None:
        return redirect("members:join_about")
    if member.status not in ("applicant", "member"):
        messages.error(request, _("Only members can offer work."))
        return redirect("core:home")
    return None


@login_required
def offer_work(request):
    """The start: go on with what was begun, or begin."""
    if (no := _refuse(request)) is not None:
        return no
    item, unit = _asked_for(request)
    draft = offering.draft_of(request.member)
    if draft is None:
        return _begin(item, unit)
    step = offering.next_step(draft)
    context = {"draft": draft, "ready": step == LOOK, "next": step, "item": item, "unit": unit}
    return render(request, "catalogue/offer/go_on.html", context)


@login_required
@require_POST
def offer_again(request):
    """Throw the answers away, and begin with something else if they want to."""
    if (no := _refuse(request)) is not None:
        return no
    offering.throw_away(request.member)
    if request.POST.get("stop"):
        messages.success(request, _("Your answers are thrown away."))
        return redirect("core:home")
    return _begin(*_asked_for(request))


@login_required
def offer_step(request, step):
    if step not in STEPS:
        raise Http404
    if (no := _refuse(request)) is not None:
        return no
    member = request.member
    draft = offering.draft_of(member) or offering.fresh(member, *_asked_for(request))
    first_open = offering.next_step(draft)
    if STEPS.index(step) > STEPS.index(first_open):  # the steps before come first
        return _step(first_open)
    number = STEPS.index(step)
    context = {
        "draft": draft,
        "a": draft.answers,
        "number": number + 1,
        "total": len(STEPS),
        "previous": STEPS[number - 1] if number else None,
        "free": draft.answers.get("kind") == "free",
    }
    if step == NEEDS:
        return _needs(request, draft, context)
    if step == LOOK:
        return _look(request, draft, context)
    form = _form(step, draft, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        draft = offering.keep(draft, step, form.answers())
        return _step(offering.next_step(draft))
    if step == WHERE:
        context.update(others=offering.others(member, draft.answers), verified=is_verified(member))
    if step == TIME:
        context["measure"] = offering.measure_words(draft.answers)
    return render(request, f"catalogue/offer/{step}.html", {**context, "form": form})


def _form(step, draft, data):
    a, member = draft.answers, draft.member
    if step == WHAT:
        return forms.WhatForm(data, answers=a)
    if step == WHERE:
        works = bool(unit_services.works_in(member))
        return forms.WhereForm(
            data,
            answers=a,
            member=member,
            mine=offering.workplaces(member, a),
            needs_reason=works and not offering.reason_of(member, a),
        )
    product = a["kind"] == "product"
    if step == HOW:
        item = Item.objects.filter(pk=a["item"]).first() if a.get("item") else None
        return (forms.HowProductForm if product else forms.HowForm)(data, answers=a, item=item)
    assert step == TIME
    form = forms.ProductTimeForm if product else forms.JobTimeForm if offering.is_job(a) else forms.SessionTimeForm
    return form(data, answers=a)


def counted_in(answers) -> str:
    if answers.get("kind") == "product":
        return "batch"
    return "job" if offering.is_job(answers) else "session"


def _number(text):
    return int(text) if (text or "").isdigit() else None


def _needs(request, draft, context):
    """What do you need? One thing at a time; each can be changed or taken away again."""
    a = draft.answers
    needs = a.get("needs", [])
    index = _number(request.POST.get("index") or request.GET.get("change"))
    if index is not None and index >= len(needs):
        index = None
    form = forms.NeedForm(counted_in=counted_in(a), need=needs[index] if index is not None else None)
    if request.method == "POST":
        do = request.POST.get("do")
        if do == "next":
            return _step(offering.next_step(offering.keep(draft, NEEDS, {})))
        if do == "remove" and index is not None:
            offering.remove_need(draft, index)
            return _step(NEEDS)
        if do == "list":
            chosen = _number(request.POST.get("list"))
            template = next((t for t in offering.lists_for(a) if t.pk == chosen), None)
            if template is not None:
                offering.use_list(draft, template)
            return _step(NEEDS)
        form = forms.NeedForm(request.POST, counted_in=counted_in(a))
        if form.is_valid():
            try:
                offering.add_need(draft, form.row(), index)
            except services.CatalogueError as e:
                messages.error(request, str(e))
            return redirect(reverse("catalogue:offer_step", args=[NEEDS]) + "#list")
    context.update(
        form=form,
        index=index,
        rows=offering.rows_of(a),
        lists=[] if needs else offering.lists_for(a),
        adding=index is not None or form.is_bound or request.GET.get("add"),
    )
    return render(request, "catalogue/offer/needs.html", context)


def _look(request, draft, context):
    """The offer as others will see it, and the button that publishes it."""
    member = request.member
    new_place = offering.workplace(member, draft.answers) is None
    form = forms.LastForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            offer = offering.publish(member, form.cleaned_data["licence"], form.cleaned_data["insured"] == "yes")
        except services.RecipeBlocked as e:
            for text in e.messages:
                messages.error(request, text)
        except services.CatalogueError as e:
            messages.error(request, str(e))
        else:
            return redirect("catalogue:offer_done", pk=offer.pk)
    sketch = offering.sketch(member, draft.answers)
    context.update(
        form=form,
        new_place=new_place,
        sketch=sketch,
        offer=sketch.offer,
        price=sketch.price,
        verified=is_verified(member),
        problems=sketch.problems,
    )
    return render(request, "catalogue/offer/look.html", context)


@login_required
def offer_done(request, pk):
    """It worked: where it is now, and what comes next."""
    offer = get_object_or_404(Offer.objects.select_related("unit", "item"), pk=pk)
    if not unit_services.is_worker(request.member, offer.unit):
        raise Http404
    waits = offer.status == "draft" or offer.unit.status == "paused"  # members chosen at random look at it first
    return render(request, "catalogue/offer/done.html", {"offer": offer, "waits": waits})


# --- The old addresses (P15.T20) lead to the path ---


@require_safe
def old_start(request, slug):
    query = f"?unit={slug}"
    if request.GET.get("item", "").isdigit():
        query += f"&item={request.GET['item']}"
    return redirect(reverse("catalogue:offer_work") + query)
