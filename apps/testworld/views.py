"""The test world's pages, under the admin's secret path (staging only, operators only)."""

from django.contrib import admin, messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from apps.operators import services as operators

from . import services
from .models import Person, Step, World


def _need_staging_operator(request):
    if not operators.on_staging() or not operators.is_operator(request.user):
        raise Http404


def _context(request, **extra):
    return {**admin.site.each_context(request), **extra}


def world_page(request):
    _need_staging_operator(request)
    if request.method == "POST":
        try:
            if request.POST.get("action") == "step":
                step = services.run_step(request.user)
                messages.success(
                    request,
                    _("Step %(n)s is done: %(ok)s things happened, the app refused %(refused)s, %(errors)s errors.")
                    % {
                        "n": step.number,
                        "ok": step.total("ok"),
                        "refused": step.total("refused"),
                        "errors": step.total("error"),
                    },  # fmt: skip
                )
                return redirect("testworld:step", number=step.number)
            if request.POST.get("action") == "change":
                services.change_world(
                    request.user,
                    request.POST.get("target_size", ""),
                    request.POST.get("lazy_share", ""),
                    request.POST.get("service_share", ""),
                    {kind: request.POST.get(f"share_{kind}", "0") for kind in services.KINDS},
                )
                messages.success(request, _("The test world's settings are saved."))
        except operators.OperatorError as e:
            messages.error(request, str(e))
        return redirect("testworld:world")
    world = World.get()
    summary = services.summary()
    kinds = [
        {"key": key, "label": label, "share": world.kind_shares.get(key, 0), "count": summary["by_kind"].get(key, 0)}
        for key, label in Person.KINDS
    ]
    steps = [
        {"step": s, "ok": s.total("ok"), "refused": s.total("refused"), "error": s.total("error")}
        for s in Step.objects.defer("log")[:15]
    ]
    return render(
        request,
        "testworld/world.html",
        _context(
            request,
            title=_("The test world"),
            world=world,
            kinds=kinds,
            summary=summary,
            steps=steps,
        ),
    )


def step_page(request, number):
    _need_staging_operator(request)
    step = get_object_or_404(Step, number=number)
    show = request.GET.get("show", "all")
    lines = [line for line in step.log if show == "all" or line.get("r") == show]
    counts = sorted(step.counts.items())
    return render(
        request,
        "testworld/step.html",
        _context(request, title=_("Step %(n)s") % {"n": step.number}, step=step, lines=lines, counts=counts, show=show),
    )


def people_page(request):
    _need_staging_operator(request)
    people = Person.objects.select_related("member", "twin_of").order_by("number")
    kind = request.GET.get("kind", "")
    if kind:
        people = people.filter(kind=kind)
    page = Paginator(people, 100).get_page(request.GET.get("page"))
    return render(
        request,
        "testworld/people.html",
        _context(request, title=_("Test people"), page=page, kind=kind, kinds=Person.KINDS),
    )
