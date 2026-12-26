import io

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.catalogue.models import Offer
from apps.core import audit
from apps.core.decorators import sensitive_action
from apps.core.notify import seen
from apps.members.assist import assist_allowed
from apps.units import services as unit_services

from . import hourly, needs, services
from .forms import JobForm, OrderForm, ReviewForm


def _qr_svg(text):
    import qrcode
    import qrcode.image.svg

    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10)
    buffer = io.BytesIO()
    image.save(buffer)
    return buffer.getvalue().decode()


def _sellable_offers(member):
    """Active products of the units the member works in."""
    unit_ids = [w.unit_id for w in member.unit_memberships.filter(left_at__isnull=True)]
    return Offer.objects.filter(unit_id__in=unit_ids, status="active", item__kind="product").select_related(
        "item", "unit"
    )


@login_required
def sell_in_person(request):
    """The seller's page: choose an offer and a quantity, then show the QR code."""
    offers = _sellable_offers(request.member)
    if request.method == "POST":
        offer = get_object_or_404(offers, pk=request.POST.get("offer") or 0)
        try:
            sale = services.create_sale(request.member, offer, request.POST.get("quantity", ""))
        except services.MarketError as e:
            messages.error(request, str(e))
        else:
            return redirect("market:sale", code=sale.code)
    return render(request, "market/sale_new.html", {"offers": offers})


@login_required
def sale_page(request, code):
    """The seller shows this to the buyer. It refreshes itself until the sale is paid or expired."""
    sale = services.get_sale(code)
    if sale is None or sale.seller_id != request.member.pk:
        raise Http404
    url = request.build_absolute_uri(reverse("market:pay", args=[sale.code]))
    context = {"sale": sale, "qr": _qr_svg(url), "pay_url": url}
    if request.htmx:
        return render(request, "market/_sale_status.html", context)
    return render(request, "market/sale_show.html", context)


def _pay(request, code):
    sale = services.get_sale(code)
    if sale is None:
        raise Http404
    if request.method == "POST":
        try:
            services.pay_sale(sale.code, request.member)
        except services.MarketError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, _("Paid. Thank you!"))
        return redirect("market:pay", code=sale.code)
    return render(request, "market/sale_pay.html", {"sale": sale, "own": sale.seller_id == request.member.pk})


@login_required
def pay(request, code):
    """The buyer's page for a scanned code. Above 10 UNIQ it asks for a recent sign-in first."""
    sale = services.get_sale(code)
    if sale is not None and sale.status == "open" and services.needs_recent_sign_in(sale):
        return sensitive_action(_pay)(request, code)
    return _pay(request, code)


# --- Reviews ---


def _review(request, kind, pk):
    from .models import Booking, OrderLine

    if kind == "line":
        thing = get_object_or_404(OrderLine.objects.select_related("offer__item", "offer__unit", "order"), pk=pk)
        if thing.order.buyer_id != request.member.pk:
            raise Http404
        offer, args = thing.offer, {"order_line": thing}
    elif kind == "job":
        from .models import Job

        thing = get_object_or_404(Job.objects.select_related("offer__item", "offer__unit"), pk=pk)
        if thing.customer_id != request.member.pk:
            raise Http404
        offer, args = thing.offer, {"job": thing}
    else:
        thing = get_object_or_404(Booking.objects.select_related("slot__offer__item", "slot__offer__unit"), pk=pk)
        if thing.customer_id != request.member.pk:
            raise Http404
        offer, args = thing.slot.offer, {"booking": thing}
    form = ReviewForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            services.write_review(request.member, **form.cleaned_data, **args)
        except services.MarketError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, _("Thank you. Your words stand next to the offer now."))
            return redirect("catalogue:offer", pk=offer.pk)
    return render(request, "market/review_form.html", {"offer": offer, "form": form})


@login_required
def review_line(request, pk):
    return _review(request, "line", pk)


@login_required
def review_booking(request, pk):
    return _review(request, "booking", pk)


@login_required
def review_job(request, pk):
    return _review(request, "job", pk)


@login_required
def unit_reviews(request, slug):
    from apps.units.models import Unit

    unit = get_object_or_404(Unit, slug=slug)
    try:
        reviews = services.reviews_for_council(request.member, unit)
    except services.MarketError:
        raise PermissionDenied from None
    return render(request, "market/unit_reviews.html", {"unit": unit, "reviews": reviews})


# --- The market ---


def _card(offer, member=None):
    from apps.logistics import geo

    average, count = services.review_summary(offer)
    postcode = getattr(member, "postcode", "") if member is not None else ""
    return {
        "offer": offer,
        "average": average,
        "count": count,
        "when": _how_soon(offer),
        "deliverable": geo.covers(offer.unit, member.country, postcode) if postcode and not offer.is_service else None,
    }


def _how_soon(offer) -> str:
    """When somebody can have it, in a few words for the card."""
    from apps.core.words import day, daytime, hm

    if offer.is_job:
        least, most = offer.job_min_minutes, offer.job_max_minutes or offer.job_min_minutes
        long = hm(least) if least == most else _("%(a)s to %(b)s, you choose") % {"a": hm(least), "b": hm(most)}
        if offer.booking_mode != "free_time":
            return long
        free = hourly.open_free_times(offer)
        return _("free: %(when)s") % {"when": daytime(free[0].starts_at)} if free else _("no free time at the moment")
    expected = services.expected_date(offer)
    if offer.is_service:
        return _("next date: %(when)s") % {"when": daytime(expected)} if expected else _("no date yet")
    return _("ready about %(day)s") % {"day": day(expected)}


def market_index(request):
    """Search and browse offers. Never ordered by price or by stars."""
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    trade = request.GET.get("trade", "")
    town = request.GET.get("town", "")
    offers = services.search_offers(request.member, q, kind, trade, town)
    cards = [_card(o, request.member) for o in offers[:300]]
    deliverable_only = request.GET.get("deliverable") == "1"
    if deliverable_only:
        cards = [c for c in cards if c["deliverable"]]
    missed = None
    if q and not offers:  # counted by area; the searcher is never stored
        missed = needs.record_search_miss(request.member, q)
    trades = sorted(
        set(
            Offer.objects.filter(status="active")
            .exclude(unit__trade_code="")
            .values_list("unit__trade_code", flat=True)
        )
    )
    return render(
        request,
        "market/index.html",
        {
            "cards": cards[:60],
            "q": q,
            "kind": kind,
            "kinds": [("", _("Everything")), ("service", _("Help")), ("product", _("Things"))],
            "trade": trade,
            "town": town,
            "deliverable_only": deliverable_only,
            "trades": trades,
            "searched": any((q, kind, trade, town, deliverable_only)),
            "missed": missed,
            "more": len(cards) > 60,
            "paused_for_euros": Offer.objects.filter(paused_for_euros=True).select_related("item", "unit")[:30],
        },
    )


def _shipment_action(request, unit, member, action):
    """The unit's steps for orders that travel: confirm the mode, send, hand to a point, courier delivered, settle."""
    from apps.logistics import services as logistics
    from apps.logistics.models import Shipment

    shipment = get_object_or_404(Shipment, pk=_int(request))
    p = request.POST
    try:
        if action == "ship_confirm":
            logistics.confirm_mode(shipment, member, p.get("mode") or None)
        elif action == "ship_send":
            logistics.mark_sent(shipment, member, p.get("tracking", ""))
        elif action == "ship_point":
            logistics.hand_to_point(shipment, member)
        elif action == "ship_delivered":
            logistics.courier_delivered(shipment, member)
        elif action == "ship_resolve":
            logistics.resolve(shipment, member, p.get("how", ""), p.get("reason", ""))
        else:
            raise Http404
    except logistics.LogisticsError as e:
        raise services.MarketError(str(e)) from None


def _delivery_from(data):
    """What the order form says about delivery: pickup, a pickup point, or delivery to a postcode."""
    from apps.logistics.models import PickupPoint

    choice = data["delivery"]
    if choice == "pickup":
        return None
    if choice.startswith("point:"):
        point = PickupPoint.objects.filter(pk=choice[6:], active=True).first()
        return {"mode": "pickup", "point": point}
    return {"mode": "deliver", "postcode": data["postcode"], "country": data["country"] or "DE"}


def _offer_again(request, offer, form):
    """The offer's page once more, with what was typed and what is wrong with it."""
    from apps.catalogue.views import offer_page

    request.order_form = form
    return offer_page(request, offer.pk)


@assist_allowed("orders")
@login_required
@require_POST
def order_offer(request, pk):
    from apps.logistics.services import points_for

    offer = get_object_or_404(Offer.objects.select_related("item", "unit"), pk=pk)
    form = OrderForm(request.POST, offer=offer, member=request.member, points=points_for(offer.unit))
    if not form.is_valid():
        return _offer_again(request, offer, form)
    data, every = form.cleaned_data, form.cleaned_data["repeat"]
    try:
        line = services.place_order(request.member, offer, data["quantity"], delivery=_delivery_from(data))
        if every:
            first = services._next_standing_date(services.today(), every)
            services.create_standing_order(request.member, offer, line.quantity, every, first_date=first)
    except services.MarketError as e:
        form.add_error(None, str(e))
        return _offer_again(request, offer, form)
    messages.success(request, _said(_("Ordered."), line.total_uniq))
    return redirect("market:my_orders")


def _said(first, amount) -> str:
    """ "Ordered. 0.5 UNIQ are set aside until you have it." """
    from apps.core.words import uniq

    if not amount:
        return first
    return f"{first} {_('%(n)s UNIQ are set aside for it, and used when everything is done.') % {'n': uniq(amount)}}"


@assist_allowed("bookings")
@login_required
@require_POST
def book_slot(request, pk):
    from .models import ServiceSlot

    slot = get_object_or_404(ServiceSlot, pk=pk)
    try:
        booking = services.book(request.member, slot)
    except services.MarketError as e:
        messages.error(request, str(e))
        return redirect("catalogue:offer", pk=slot.offer_id)
    messages.success(request, _said(_("Your place is booked."), booking.price_uniq if booking.hold_id else 0))
    return redirect("market:my_orders")


# --- Jobs by the hour (P15.T23) ---


def _minutes_from(p, hours_key="hours", minutes_key="minutes"):
    """The answer to "How long?" in whole minutes: the two fields for hours and quarter hours, or hours typed as 2.5."""
    from decimal import Decimal, InvalidOperation

    from django.core.exceptions import ValidationError

    from apps.core.fields import read_duration

    if "time_h" in p or "time_m" in p:
        try:
            return read_duration(p, least=0) or 0  # what 0 means is for the service to say
        except ValidationError as e:
            raise services.MarketError(" ".join(e.messages)) from None
    try:
        whole = int(Decimal((p.get(hours_key) or "0").replace(",", ".")) * 60)
        return whole + int(p.get(minutes_key) or 0)
    except (InvalidOperation, ValueError, OverflowError):
        raise services.MarketError(_("Please write the hours as a number, for example 2.5.")) from None


@assist_allowed("bookings")
@login_required
@require_POST
def ask_job(request, pk):
    offer = get_object_or_404(Offer.objects.select_related("item", "unit"), pk=pk)
    form = JobForm(request.POST, offer=offer)
    if not form.is_valid():
        return _offer_again(request, offer, form)
    data = form.cleaned_data
    try:
        job = hourly.ask_job(
            request.member,
            offer,
            data["time"],
            wished_date=data["wished_date"],
            wished_time=data["wished_time"],
            note=data["note"],
            acted_by=getattr(request, "acting_helper", None),
        )
    except services.MarketError as e:
        form.add_error(None, str(e))
        return _offer_again(request, offer, form)
    said = _("%(who)s gets your question now, and you get a message with the answer.") % {"who": offer.unit.name}
    messages.success(request, _said(said, job.price_uniq))
    return redirect("market:my_orders")


@assist_allowed("bookings")
@login_required
@require_POST
def pick_time(request, pk):
    """The customer picks a start and the hours in a free time (P15.T24)."""
    from datetime import datetime

    from .models import FreeTime

    free = get_object_or_404(FreeTime.objects.select_related("offer__item", "offer__unit"), pk=pk)
    offer = free.offer
    form = JobForm(request.POST, offer=offer, free=free)
    form.free_pk = free.pk
    if not form.is_valid():
        return _offer_again(request, offer, form)
    data, day = form.cleaned_data, free.starts_at.astimezone(services.BERLIN).date()
    try:
        job = hourly.pick_free_time(
            request.member,
            free,
            datetime.combine(day, data["start"], tzinfo=services.BERLIN),
            data["time"],
            note=data["note"],
            acted_by=getattr(request, "acting_helper", None),
        )
    except services.MarketError as e:
        form.add_error(None, str(e))
        return _offer_again(request, offer, form)
    messages.success(request, _said(_("It is agreed."), job.price_uniq))
    return redirect("market:my_orders")


CUSTOMER_JOB_ACTIONS = ("cancel", "accept_proposal", "decline_proposal", "confirm", "accept_extra", "dispute")
PROVIDER_JOB_ACTIONS = ("accept", "propose", "decline", "provider_cancel", "done", "no_show")


@login_required
@require_POST
def job_action(request, pk, action):
    from .hourly import (
        accept_job,
        answer_proposal,
        cancel_job,
        confirm_job,
        decline_job,
        dispute_job,
        no_show_job,
        propose_job,
        report_done,
    )
    from .models import Job

    job = get_object_or_404(Job.objects.select_related("offer__unit"), pk=pk)
    member, p = request.member, request.POST
    if action in CUSTOMER_JOB_ACTIONS:
        if job.customer_id != member.pk:
            raise Http404
        back = redirect("market:my_orders")
    elif action in PROVIDER_JOB_ACTIONS:
        if not unit_services.is_worker(member, job.offer.unit):
            raise Http404
        back = _back(request, job.offer.unit)
    else:
        raise Http404
    said = ""
    who = {"who": job.customer.display_name, "what": job.offer.item.name}
    try:
        if action == "cancel":
            cancel_job(job, member)
        elif action in ("accept_proposal", "decline_proposal"):
            answer_proposal(job, member, action == "accept_proposal")
        elif action in ("confirm", "accept_extra"):
            confirm_job(job, member, accept_extra=action == "accept_extra")
        elif action == "dispute":
            dispute_job(job, member, p.get("text", ""))
        elif action == "accept":
            job = accept_job(job, member, _moment(p))
            said = _("Agreed. %(who)s gets a message, and you find it under “What comes next”.") % who
        elif action == "propose":
            minutes = _minutes_from(p) if any(p.get(k) for k in ("hours", "minutes", "time_h")) else None
            propose_job(job, member, _moment(p), minutes or None, p.get("note", ""))
            said = _("Sent. %(who)s says yes or no to your time.") % who
        elif action == "decline":
            decline_job(job, member, p.get("reason", ""))
            said = _("%(who)s gets a message that you cannot do it.") % who
        elif action == "provider_cancel":
            cancel_job(job, member)
        elif action == "done":
            report_done(job, member, _minutes_from(p))
            said = _("Thank you. Now %(who)s is asked whether everything is right. Then you get your UNIQ.") % who
        elif action == "no_show":
            no_show_job(job, member)
            said = _("Written down: %(who)s was not there.") % who
    except services.MarketError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, said or _("Done."))
    return back


# --- Messages: "Ask the provider" (P15.T25) ---


@login_required
def ask_provider(request, pk):
    """Start or continue the member's conversation with the unit of this offer."""
    from apps.core.ratelimit import hit

    from . import conversations

    offer = get_object_or_404(Offer.objects.select_related("item", "unit"), pk=pk)
    existing = conversations.conversation_for(request.member, offer)
    if request.method == "POST":
        limit = get_param_value("security.comments_per_member_per_hour")
        if not hit(f"messages:{request.member.pk}", limit, 3600):
            messages.error(request, _("You wrote many messages in the last hour. Please wait a little."))
            return redirect("catalogue:offer", pk=pk)
        try:
            message = conversations.send(request.member, offer=offer, text=request.POST.get("text", ""))
        except services.MarketError as e:
            messages.error(request, str(e))
        else:
            return redirect("market:conversation", pk=message.conversation_id)
    elif existing is not None:
        return redirect("market:conversation", pk=existing.pk)
    return render(request, "market/ask_provider.html", {"offer": offer})


@login_required
def conversation_page(request, pk):
    from apps.core.ratelimit import hit

    from . import conversations
    from .models import Conversation

    conversation = get_object_or_404(Conversation.objects.select_related("offer__item", "offer__unit", "member"), pk=pk)
    helping = None
    if not conversations.can_read(request.member, conversation):
        helping = conversations.mediation_for(request.member, conversation)  # reading only (P15.T28)
        if helping is None or request.method == "POST":
            raise Http404
        audit.record(request.member.number, "conversation.read_by_mediator", conversation, ticket=helping.number)
    if request.method == "POST":
        limit = get_param_value("security.comments_per_member_per_hour")
        if not hit(f"messages:{request.member.pk}", limit, 3600):
            messages.error(request, _("You wrote many messages in the last hour. Please wait a little."))
        else:
            try:
                conversations.send(request.member, conversation=conversation, text=request.POST.get("text", ""))
            except services.MarketError as e:
                messages.error(request, str(e))
        return redirect("market:conversation", pk=pk)
    if helping is None and request.acting_consent is None:  # a helper who reads for somebody else does not count
        seen(request.member, request.path)
    return render(
        request,
        "market/conversation.html",
        {
            "c": conversation,
            "thread": conversation.messages.select_related("author"),
            "as_unit": conversation.member_id != request.member.pk,
            "helping": helping,
        },
    )


@login_required
def my_messages(request):
    from . import conversations

    return render(request, "market/my_messages.html", {"conversations": conversations.conversations_of(request.member)})


def get_param_value(key):
    from apps.rules.services import get_param

    return get_param(key)


# --- My orders ---


@login_required
def my_orders(request):
    """What I ordered and booked: what waits for my answer, what is still to come, what comes again, what is over."""
    from . import bought

    found = bought.all_of(request.member)
    return render(request, "market/my_orders.html", {**found, "reasons": services.DISPUTE_REASONS})


@login_required
@require_POST
def my_order_action(request, kind, pk, action):
    from .models import Booking, OrderLine, StandingOrder

    member = request.member
    try:
        if kind == "line":
            line = get_object_or_404(OrderLine, pk=pk, order__buyer=member)
            if action == "cancel":
                services.cancel_line(line, member)
            elif action == "confirm":
                services.confirm_received(line, member)
            elif action == "refuse":
                services.refuse(line, member)
            elif action == "dispute":
                services.dispute(line, member, request.POST.get("reason", ""), request.POST.get("text", ""))
            else:
                raise Http404
        elif kind == "booking":
            booking = get_object_or_404(Booking, pk=pk, customer=member)
            if action == "cancel":
                services.cancel_booking(booking, member)
            elif action == "confirm":
                services.confirm_performed(booking, member)
            elif action == "dispute":
                services.dispute_booking(booking, member, request.POST.get("text", ""))
            else:
                raise Http404
        elif kind == "standing":
            so = get_object_or_404(StandingOrder, pk=pk, member=member)
            if action == "pause":
                services.pause_standing_order(so, member)
            elif action == "resume":
                services.resume_standing_order(so, member)
            elif action == "end":
                services.end_standing_order(so, member)
            else:
                raise Http404
        else:
            raise Http404
    except services.MarketError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, _("Done."))
    return redirect("market:my_orders")


# --- The unit's Work page ---


def _worker_unit(request, slug):
    from apps.units.models import Unit

    unit = get_object_or_404(Unit, slug=slug)
    if not unit_services.is_worker(request.member, unit):
        raise PermissionDenied
    return unit


@login_required
def unit_work(request, slug):
    """What is to do at one unit (P15.T34): only what is there, the rest is under "Show more"."""
    from django.db.models import Min, Q

    from apps.logistics.models import Shipment
    from apps.units import to_enter

    from . import conversations, hourly, supplies
    from .models import InputRequest, Job, OrderLine, ProductionOrder, PurchaseNeed, ServiceSlot

    unit = _worker_unit(request, slug)
    member, now = request.member, timezone.now()
    jobs = Job.objects.filter(offer__unit=unit).select_related("offer__item", "customer", "provider")
    slots = ServiceSlot.objects.filter(offer__unit=unit, status__in=["open", "full"], starts_at__gt=now)
    owners = ("production_order__offer__unit", "job__offer__unit", "slot__offer__unit", "supply__offer__unit")
    needs = InputRequest.objects.filter(
        Q(production_order__offer__unit=unit)
        | Q(job__offer__unit=unit)
        | Q(slot__offer__unit=unit)
        | Q(supply__unit=unit)
    )
    needs = needs.exclude(status__in=["cancelled", "received"]).exclude(source="buy_outside")  # those are in one list
    to_bring = InputRequest.objects.filter(provided_by=member, source="own_free", status="open")
    if unit_services.works_alone(unit):  # what they bring for their own work is there already
        needs = needs.exclude(source="own_free", provided_by=member)
        to_bring = to_bring.exclude(pk__in=_own_things(member, unit))
    to_deliver = InputRequest.objects.filter(
        supplier_offer__unit=unit,
        source="unicorn",
        status__in=["open", "confirmed"],
        child_production_order__isnull=False,
    )
    lines = OrderLine.objects.filter(offer__unit=unit, status__in=[OrderLine.READY, OrderLine.FROM_STOCK])
    lines = lines.exclude(order__kind="outside").select_related("offer__item", "order__buyer", "shipment")
    shipments = Shipment.objects.filter(line__offer__unit=unit).exclude(mode="pickup").exclude(status="delivered")
    offers = list(Offer.objects.filter(unit=unit, status="active").select_related("item"))
    free_time_offers = [o for o in offers if o.is_job and o.booking_mode == "free_time"]
    free_times = [ft for o in free_time_offers for ft in hourly.open_free_times(o, days=90)]
    to_make = list(
        ProductionOrder.objects.filter(offer__unit=unit, status="open")
        .select_related("offer__item")
        .order_by("due_date", "id")
    )
    not_begun = {f"batch-{po.pk}" for po in to_make}  # these have "Start" first
    hours = [row for row in to_enter.for_unit(member, unit) if not row.later and row.key not in not_begun]
    todo = {
        "asked": list(jobs.filter(status="asked").order_by("created_at")),
        "hours": hours,
        "messages_new": conversations.unread(member, unit),
        "to_make": to_make,
        "to_bring": list(to_bring.select_related("item__uom", *owners)),
        "to_deliver": list(to_deliver.select_related("item__uom", *owners).order_by("due_date")),
        "ready": [x for x in lines if getattr(x, "shipment", None) is None or x.shipment.mode == "pickup"],
        "shipments": list(
            shipments.select_related("line__offer__item", "carrier", "pickup_point", "line__order__buyer")[:30]
        ),
        "courier_jobs": list(
            Shipment.objects.filter(courier_line__offer__unit=unit, status="sent").select_related("line__offer__item")
        ),
        "thing_questions": supplies.questions(unit),
    }
    later = {
        "agreed": list(jobs.filter(status="booked", starts_at__gt=now).order_by("starts_at")),
        "slots": list(slots.select_related("offer__item").prefetch_related("bookings__customer").order_by("starts_at")),
        "free_times": sorted(free_times, key=lambda ft: ft.starts_at),
        "needs": list(needs.select_related("item__uom", "supplier_offer__unit", "provided_by", *owners)),
        "things": supplies.in_use(unit),
        "purchase_needs": list(
            PurchaseNeed.objects.filter(unit=unit, status__in=["open", "requested"], quantity__gt=0)
            .annotate(first=Min("requests__due_date", filter=~Q(requests__status="cancelled")))
            .select_related("item__uom")
            .order_by("month", "item__name")
        ),
        "answered": list(jobs.filter(status__in=["proposed", "done", "disputed"]).order_by("-created_at")[:20]),
    }
    return render(
        request,
        "market/unit_work.html",
        {
            **todo,
            **later,
            "unit": unit,
            "something_to_do": any(todo.values()),
            "can_edit": unit_services.can_edit_unit(member, unit),
            "conversations": conversations.of_unit(unit),
            "free_time_offers": free_time_offers,
            "service_offers": [o for o in offers if o.is_service and not o.is_job],
            "product_offers": [o for o in offers if not o.is_service],
            "continuous": unit.mode == "continuous",
            "offers": offers,
        },
    )


def _own_things(member, unit):
    from django.db.models import Q

    from .models import InputRequest

    mine = InputRequest.objects.filter(provided_by=member, source="own_free")
    return mine.filter(
        Q(production_order__offer__unit=unit)
        | Q(job__offer__unit=unit)
        | Q(slot__offer__unit=unit)
        | Q(supply__unit=unit)
    ).values("pk")


def _int(request, name="id"):
    try:
        return int(request.POST.get(name, ""))
    except ValueError:
        raise Http404 from None


def _when(text):
    """A date and time typed as 2026-12-01 10:00 (Europe/Berlin)."""
    from datetime import datetime

    try:
        return datetime.strptime(text.strip().replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=services.BERLIN)
    except ValueError:
        raise services.MarketError(_("Please choose the day and the time.")) from None


def _moment(p):
    """A day and a time from their two fields, or typed as one."""
    return _when(p.get("starts_at") or f"{p.get('day', '')} {p.get('clock', '')[:5]}")


def _back(request, unit):
    """An answer leads back to the page it was given on: "Enter my hours", or the unit's Work page (P15.T34)."""
    if request.POST.get("back") == "hours":
        return redirect("units:my_hours")
    return redirect("market:work", slug=unit.slug)


@login_required
@require_POST
def unit_work_action(request, slug, action):
    from datetime import date, datetime

    from .models import Booking, InputRequest, OrderLine, ProductionOrder, ServiceSlot

    unit = _worker_unit(request, slug)
    member, p = request.member, request.POST
    done = ""
    try:
        if action in ("start", "complete", "hours"):
            po = get_object_or_404(ProductionOrder, pk=_int(request), offer__unit=unit)
            if action == "start":
                services.start_production(po, member)
            elif action == "complete":
                services.complete_production(po, member, p.get("quantity_done", ""))
            else:
                try:
                    day = date.fromisoformat(p.get("date") or services.today().isoformat())
                except ValueError:
                    raise services.MarketError(_("Please choose the day.")) from None
                finished = p.get("finished") == "yes"
                made = p.get("quantity_done", "") if finished else None
                services.enter_batch(member, po, day, _minutes_from(p) or None, made)
                done = _("Thank you. It is written down, and whoever ordered is told.") if finished else ""
                done = done or _("Thank you. Your hours are written down.")
        elif action == "hand_over":
            services.hand_over(get_object_or_404(OrderLine, pk=_int(request), offer__unit=unit), member)
        elif action.startswith("ship_"):
            _shipment_action(request, unit, member, action)
        elif action == "deliver_service_input":
            req = get_object_or_404(InputRequest, pk=_int(request), supplier_offer__unit=unit)
            services.deliver_service_input(req, member, _minutes_from(p))
            done = _("Thank you. Your hours are written down.")
        elif action in ("confirm_input", "deliver_input", "receive_input"):
            req = get_object_or_404(InputRequest, pk=_int(request))
            if action == "confirm_input":
                services.confirm_input(req, member)
            elif action == "deliver_input":
                services.mark_delivered(req, member)
            else:
                services.mark_received(req, member)
        elif action.startswith("thing_"):
            done = _thing_action(unit, member, action, _int(request))
        elif action in ("performed", "cancel_slot", "no_show"):
            if action == "no_show":
                services.mark_no_show(get_object_or_404(Booking, pk=_int(request), slot__offer__unit=unit), member)
            else:
                slot = get_object_or_404(ServiceSlot, pk=_int(request), offer__unit=unit)
                (services.mark_performed if action == "performed" else services.cancel_slot)(slot, member)
                if action == "performed":
                    done = _("Thank you. Now everybody who came is asked whether it is right. Then you get your UNIQ.")
        elif action == "new_slots":
            offer = get_object_or_404(Offer, pk=_int(request, "offer"), unit=unit)
            services.create_weekly_slots(member, offer, _moment(p), _weeks(p))
        elif action in ("advance", "own_initiative"):
            offer = get_object_or_404(Offer, pk=_int(request, "offer"), unit=unit)
            if action == "advance":
                services.start_advance(offer, p.get("quantity", ""), member, estimate=p.get("estimate") or None)
            else:
                services.start_own_initiative(offer, p.get("quantity", ""), member)
        elif action == "free_time_add":
            from . import hourly

            offer = get_object_or_404(Offer, pk=_int(request, "offer"), unit=unit)
            start = _moment(p)
            try:
                end_clock = datetime.strptime((p.get("ends") or "").strip(), "%H:%M").time()
            except ValueError:
                raise services.MarketError(_("Please choose until when.")) from None
            end = start.replace(hour=end_clock.hour, minute=end_clock.minute)
            hourly.add_weekly_free_times(member, offer, start, end, _weeks(p))
        elif action == "free_time_remove":
            from . import hourly
            from .models import FreeTime

            hourly.remove_free_time(member, get_object_or_404(FreeTime, pk=_int(request), offer__unit=unit))
        elif action == "weekly_plan":
            offer = get_object_or_404(Offer, pk=_int(request, "offer"), unit=unit)
            services.set_weekly_plan(member, offer, p.get("quantity", ""), p.get("reason", ""))
        else:
            raise Http404
    except (services.MarketError, unit_services.UnitError) as e:
        messages.error(request, str(e))
    else:
        messages.success(request, done or _("Done."))
    return _back(request, unit)


# --- "Enter my hours" (P15.T34): the same answers as on the Work page, and only these. A helper may give them for
# --- somebody who agreed to it (docs/05 section 1): they write hours down, and others say whether they are right.


@assist_allowed("hours_entry")
@login_required
@require_POST
def enter_work(request, slug, action):
    if action not in ("hours", "performed", "no_show", "deliver_service_input"):
        raise Http404
    return unit_work_action(request, slug, action)


@assist_allowed("hours_entry")
@login_required
@require_POST
def enter_job(request, pk, action):
    if action not in ("done", "no_show"):
        raise Http404
    return job_action(request, pk, action)


def _weeks(p) -> int:
    try:
        return int(p.get("weeks") or 1)
    except ValueError:
        raise services.MarketError(_("Please write the number of weeks, for example 4.")) from None


def _thing_action(unit, member, action, pk):
    """A thing in use is finished, broke or was lost; or the real number is taken or not (P15.T29)."""
    from apps.catalogue import words

    from . import supplies
    from .models import RunningSupply

    thing = get_object_or_404(RunningSupply, pk=pk, unit=unit)
    if action in ("thing_finished", "thing_broke"):
        thing = supplies.finish(member, thing, broke=action == "thing_broke")
    elif action in ("thing_real", "thing_keep"):
        thing = supplies.answer_real(member, thing, take=action == "thing_real")
    else:
        raise Http404
    supplies.with_numbers(thing)
    if action == "thing_finished" and thing.rhythm == "lasting" and thing.expected and thing.used_share > 0:
        return _("Thank you. This one lasted for %(work)s, so from now on the price counts with that.") % {
            "work": words.work(thing.expected, thing.counted_in)
        }
    if action == "thing_real":
        return _("From now on the price counts with %(work)s.") % {"work": words.work(thing.expected, thing.counted_in)}
    return ""


# --- The needs board ---


def needs_board(request):
    board = needs.needs_board(request.member)
    return render(
        request,
        "market/needs.html",
        {**board, "member": request.member},
    )


@login_required
@require_POST
def join_waiting_list(request, pk):
    from apps.catalogue.models import Item

    item = get_object_or_404(Item, pk=pk)
    try:
        if request.POST.get("leave"):
            needs.leave_waiting_list(request.member, item)
            messages.success(request, _("You are off the waiting list."))
        else:
            needs.join_waiting_list(request.member, item, request.POST.get("quantity") or 1)
            messages.success(request, _("We will tell you when it is available."))
    except services.MarketError as e:
        messages.error(request, str(e))
    return redirect("catalogue:item", pk=item.pk)
