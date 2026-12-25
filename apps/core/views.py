import re
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from . import places, waiting


def home(request):
    """The page that asks "What do you want to do?" (P15.T31): what waits, then four big buttons, then the rest."""
    member = getattr(request, "member", None)
    if member is None:  # a visitor, or somebody who has an account and still has to say who they are
        return render(request, "core/home_visitor.html")
    if member.status == "applicant":
        from apps.members.services import joining_steps

        steps = joining_steps(member)
        return render(
            request, "core/home_joining.html", {"steps": steps, "missing": [s for s in steps if not s["done"]]}
        )
    return render(request, "core/home.html", {**_my_uniq(member), **_my_things(member)})


def _my_uniq(member) -> dict:
    from apps.ledger import services as ledger

    try:
        account = ledger.member_account(member)
    except ledger.LedgerError:  # no account yet
        return {}
    balance = ledger.balance(account)
    return {"balance": balance, "set_aside": balance - ledger.available(account)}


def _my_things(member) -> dict:
    from apps.bodies.views import my_bodies
    from apps.ledger.services import current_period
    from apps.market.models import OrderLine
    from apps.units.services import my_hours_totals, my_units_overview

    by_month, _by_unit = my_hours_totals(member)
    key = f"{current_period().year}-{current_period().month:02d}"
    this = next((row for row in by_month if row[0] == key), None)
    on_the_way = OrderLine.objects.filter(order__buyer=member).exclude(status__in=("delivered", "cancelled", "refused"))
    return {
        "waiting": waiting.for_member(member),
        "coming": waiting.coming_for(member),
        "month": {"minutes": this[1], "gross": this[2], "tax": this[3], "net": this[4]} if this else None,
        "orders": on_the_way.select_related("offer__item")[:5],
        "my_bodies": my_bodies(member),
        "my_units": my_units_overview(member),
    }


@login_required
def my_work(request):
    """The place "My work": what to do now, what comes next, and the pages behind it."""
    from apps.units.services import my_units_overview

    member = request.member
    if member is None:
        return redirect("members:join_about")
    kinds = (waiting.WORK,)
    return render(
        request,
        "core/work.html",
        {
            "waiting": waiting.for_member(member, kinds),
            "coming": waiting.coming_for(member, days=14, kinds=kinds),
            "my_units": my_units_overview(member),
        },
    )


def decide(request):
    """The place "Decide". Visitors may look; members see first what waits for their answer."""
    member = getattr(request, "member", None)
    return render(request, "core/decide.html", {"waiting": waiting.for_member(member, (waiting.DECIDE,))})


def everything(request):
    """All pages on one page, with a search field that also knows the book's words (P15.T31)."""
    member = getattr(request, "member", None)
    q = request.GET.get("q", "").strip()[:60]
    groups = []
    for title, line, icon, url, pages in places.everything(member):
        if q:
            pages = [p for p in pages if places.matches(p, q)]
        if pages:
            groups.append({"title": title, "line": line, "icon": icon, "url": url, "pages": pages})
    return render(request, "core/everything.html", {"q": q, "groups": groups})


def offline(request):
    return render(request, "offline.html")


def service_worker(request):
    """Serve sw.js from the site root so it can control every page."""
    js = (Path(settings.BASE_DIR) / "static" / "sw.js").read_text()
    js = js.replace("__UNICORN_VERSION__", re.sub(r"[^A-Za-z0-9._-]", "-", str(settings.UNICORN_VERSION)))
    response = HttpResponse(js, content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    return response


def security_txt(request):
    """Where to report a security problem (RFC 9116). Without a contact address there is nothing to show."""
    if not settings.SECURITY_CONTACT:
        raise Http404
    expires = timezone.now() + timedelta(days=365)
    lines = [
        f"Contact: mailto:{settings.SECURITY_CONTACT}",
        f"Expires: {expires:%Y-%m-%dT%H:%M:%SZ}",
        "Preferred-Languages: en",
        f"Canonical: {settings.SITE_URL.rstrip('/')}/.well-known/security.txt",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


def healthz(request):
    """Answers ok, or 503 with the NAMES of the failed checks and nothing more (P15.T08)."""
    from . import health

    failed = health.failed_checks()
    if failed:
        return JsonResponse({"status": "fail", "checks": failed}, status=503)
    return JsonResponse({"status": "ok"})


# --- Legal pages (P14.T07): Markdown files that change only with a release ---

LEGAL_PAGES = {
    "imprint": ("Imprint", "content/legal/imprint.md"),
    "privacy": ("Privacy notice", "content/legal/privacy.md"),
    "terms": ("Terms of use", "content/legal/terms.md"),
    "third-party": ("Third-party notices", "THIRD_PARTY.md"),
}


def legal_page(request, name):
    from django.http import Http404

    from .markdown import render as markdown

    try:
        title, path = LEGAL_PAGES[name]
    except KeyError:
        raise Http404 from None
    text = (Path(settings.BASE_DIR) / path).read_text()
    return render(request, "core/legal.html", {"title": title, "html": markdown(text)})


def server_error(request):
    """The error page shows the request id, so that a member can report it without sending any personal data."""
    from django.http import HttpResponseServerError
    from django.template.loader import render_to_string

    from .logging import current_request_id

    body = render_to_string("500.html", {"request_id": getattr(request, "id", "") or current_request_id()})
    return HttpResponseServerError(body)
