from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import (
    Booking,
    Conversation,
    DemandSignal,
    FreeTime,
    InputRequest,
    Job,
    Message,
    Order,
    OrderLine,
    PlausibilityRecord,
    ProductionOrder,
    PurchaseNeed,
    Review,
    RunningSupply,
    Sale,
    SearchMiss,
    ServiceSlot,
    StandingOrder,
    StockLot,
    WaitingListEntry,
    WasteRecord,
    WeeklyPlan,
)


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    list_display = ("id", "buyer", "kind", "delivery_mode", "created_at")


@admin.register(OrderLine)
class OrderLineAdmin(ReadOnlyAdmin):
    list_display = ("id", "order", "offer", "quantity", "total_uniq", "status")


@admin.register(ProductionOrder)
class ProductionOrderAdmin(ReadOnlyAdmin):
    list_display = ("id", "offer", "quantity", "origin", "status", "due_date")


@admin.register(WeeklyPlan)
class WeeklyPlanAdmin(ReadOnlyAdmin):
    list_display = ("offer", "quantity_per_week", "valid_from")


@admin.register(InputRequest)
class InputRequestAdmin(ReadOnlyAdmin):
    list_display = ("id", "production_order", "item", "quantity", "source", "status", "due_date")


@admin.register(RunningSupply)
class RunningSupplyAdmin(ReadOnlyAdmin):
    list_display = ("unit", "item", "rhythm", "starts_on", "ends_on", "used_share", "status")


@admin.register(PurchaseNeed)
class PurchaseNeedAdmin(ReadOnlyAdmin):
    list_display = ("unit", "item", "month", "quantity", "euro_estimate", "status")


@admin.register(StockLot)
class StockLotAdmin(ReadOnlyAdmin):
    list_display = ("id", "offer", "quantity", "quantity_left", "origin", "status", "expires_at")


@admin.register(WasteRecord)
class WasteRecordAdmin(ReadOnlyAdmin):
    list_display = ("lot", "quantity", "hours", "period", "created_at")


@admin.register(ServiceSlot)
class ServiceSlotAdmin(ReadOnlyAdmin):
    list_display = ("id", "offer", "provider", "starts_at", "capacity_left", "status")


@admin.register(Conversation)
class ConversationAdmin(ReadOnlyAdmin):
    list_display = ("id", "offer", "member", "last_message_at")


@admin.register(Message)
class MessageAdmin(ReadOnlyAdmin):
    list_display = ("id", "conversation", "author", "created_at")
    exclude = ("text",)  # private between the member and the unit


@admin.register(FreeTime)
class FreeTimeAdmin(ReadOnlyAdmin):
    list_display = ("id", "offer", "provider", "starts_at", "ends_at", "removed")


@admin.register(Job)
class JobAdmin(ReadOnlyAdmin):
    list_display = ("id", "offer", "customer", "provider", "minutes", "status", "starts_at")


@admin.register(Booking)
class BookingAdmin(ReadOnlyAdmin):
    list_display = ("id", "slot", "customer", "price_uniq", "status")


@admin.register(StandingOrder)
class StandingOrderAdmin(ReadOnlyAdmin):
    list_display = ("member", "offer", "quantity", "every", "next_date", "status")


@admin.register(Sale)
class SaleAdmin(ReadOnlyAdmin):
    list_display = ("code", "offer", "quantity", "amount_uniq", "status", "expires_at")


@admin.register(PlausibilityRecord)
class PlausibilityRecordAdmin(ReadOnlyAdmin):
    list_display = ("offer", "month", "kind", "value", "flagged", "notified")


@admin.register(Review)
class ReviewAdmin(ReadOnlyAdmin):
    list_display = ("offer", "author", "stars", "created_at")


@admin.register(WaitingListEntry)
class WaitingListEntryAdmin(ReadOnlyAdmin):
    list_display = ("member", "item", "quantity", "created_at", "fulfilled_at")


@admin.register(SearchMiss)
class SearchMissAdmin(ReadOnlyAdmin):
    list_display = ("text", "area", "month", "count")


@admin.register(DemandSignal)
class DemandSignalAdmin(ReadOnlyAdmin):
    list_display = ("offer", "month", "demand", "supply", "ratio", "flag")
