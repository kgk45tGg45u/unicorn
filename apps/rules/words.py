"""The rules in everyday words (P15.T35): a short name, what its number counts, and a sentence where it helps.

`config/defaults.yaml` and docs/01 keep the exact rules; nothing here changes them. A rule without an entry is shown
with the words of the file, so a new rule never breaks a page (a test looks that every rule has its words here).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from django.utils.formats import date_format
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _

from apps.core.words import decimal, euros, plain


@dataclass(frozen=True)
class Words:
    name: str
    kind: str = ""  # what the number counts, see `amount`
    more: str = ""


W = Words
RULES = {
    # --- Work, prices and tax ---
    "economy.uniq_per_hour": W(
        _("What one hour of work is worth"), "uniq", _("The same for everybody and for every kind of work, before tax.")
    ),
    "economy.flat_tax.method": W(
        _("How the tax is found"),
        "",
        _("It can follow what was really needed, or be a number that the members choose."),
    ),
    "economy.flat_tax.min": W(_("The lowest tax there can be"), "%"),
    "economy.flat_tax.max": W(_("The highest tax there can be"), "%"),
    "economy.flat_tax.fixed_rate": W(_("The tax when members choose a fixed number"), "%"),
    "economy.flat_tax.start_rate": W(
        _("The tax of the very first month"), "%", _("Later the tax follows what was really needed.")
    ),
    "economy.social_share_start": W(
        _("The part of all hours for free social services at the start"),
        "%",
        _("For example care for people who cannot work, and the hours for deciding together."),
    ),
    "economy.social_share_end": W(
        _("The part of all hours for free social services later"),
        "%",
        _("When every member can live without a job outside Unicorn."),
    ),
    "economy.accumulation_share": W(
        _("The part of all hours for our own tools and workplaces"), "%", _("The tax pays for it.")
    ),
    "economy.outside_sales_cap_share": W(_("The part of our work that we may sell to people outside at most"), "%"),
    "economy.tools_from_outside_sales_share": W(
        _("The part of our new tools that extra sales to people outside should pay for"), "%"
    ),
    "economy.activation_share": W(
        _("The part of new tools and workplaces for kinds of work that we do not have yet"), "%"
    ),
    "economy.euro_priority": W(_("What comes first when euros are short"), ""),
    "economy.min_offer_share_when_euros_short": W(
        _("How much of what members usually buy stays on offer when euros are short"),
        "%",
        _("The things that need the fewest euros stay."),
    ),
    "economy.tax_on_outside_sales_estimate": W(
        _("What a seller keeps for their own taxes"),
        "%",
        _("The part of the money from a sale to somebody outside. Sellers can change it for themselves and say why."),
    ),
    "economy.issue_tolerance_share": W(_("How many more hours than planned can be paid before everybody is told"), "%"),
    "economy.fund1_deficit_years": W(
        _("How many years the UNIQ that nobody spends may become more"),
        "y",
        _("After that the plan has to make them fewer, or keep them at what members usually save."),
    ),
    "economy.savings_target_months": W(
        _("How much members usually want to save"), "mo", _("Counted in months of what they spend.")
    ),
    "economy.products.advance_share": W(
        _("How much more than ordered a workplace may make"), "%", _("So that something is there when new orders come.")
    ),
    "economy.products.outside_advance_share": W(
        _("How much more than ordered a workplace may make for people outside"), "%"
    ),
    "economy.products.own_initiative_pay": W(
        _("When the hours for things that nobody has ordered are paid"),
        "",
        _("If they were paid too early, there could be more UNIQ than things to buy."),
    ),
    "economy.products.unsold_after_days": W(_("After how many days things that nobody buys are written off"), "d"),
    "economy.products.cancel_rule": W(_("Until when an order can be taken back for free")),
    "economy.services.pay_rule": W(_("When the hours of a service are paid")),
    "economy.services.customer_confirm_hours": W(
        _("How long a customer can say that something was wrong with a service"),
        "h",
        _("After that it counts as done."),
    ),
    "economy.services.no_show_paid": W(_("Is an hour paid when the customer does not come?")),
    "economy.retirement.suggest_on_alarm": W(
        _("Does Unicorn suggest to save for later when too many UNIQ are not spent?"),
        "",
        _("It is only a suggestion. Nothing moves without you."),
    ),
    "economy.retirement.suggest_share": W(
        _("How much it suggests to save for later"),
        "%",
        _("The part of what somebody has more than members usually save."),
    ),
    "economy.retirement.payout_months": W(_("How long savings for later are paid back"), "mo", _("In equal parts.")),
    "economy.retirement.early_withdrawal_max_share_per_month": W(
        _("How much of the savings for later can be taken out in a month before the pension age"), "%"
    ),
    "economy.pension.enabled": W(
        _("Is there a pension?"),
        "",
        _("The same for everybody who is old enough or cannot work. The tax pays for it."),
    ),
    "economy.pension.qualifying_active_months": W(
        _("How many months somebody has to take part before they can get the pension"), "mo"
    ),
    "economy.pension.active_month_min_hours": W(
        _("How many hours of work make a month count for the pension"),
        "h",
        _("Months in which somebody was ill or cared for others count too."),
    ),
    "economy.pension.share_of_median_net": W(
        _("How high the pension is"), "%", _("Compared with what a member in the middle has in a month after tax.")
    ),
    "economy.pension.age": W(_("From what age the pension is paid in Germany"), "y"),
    "economy.benefits.distribution": W(_("Who gets help with their bills first")),
    "economy.benefits.may_start": W(_("When the help with bills may start")),
    "economy.benefits.min_attractiveness": W(
        _("How good an hour in Unicorn has to be before the help with bills grows"),
        "x",
        _("Compared with an hour in a usual job. 1.15 means: an hour here buys 15% more."),
    ),
    "economy.benefits.adjust_months": W(
        _("How slowly the help with bills changes"),
        "mo",
        _("So long it takes until it is as high as the shared euros can carry."),
    ),
    "economy.benefits.cut_per_month_below_min_reserve": W(
        _("How much less help with bills there is each month while the shared euros are nearly used up"), "%"
    ),
    "economy.benefits.guarantee": W(
        _("Is everybody at least as well off with the things they need as without Unicorn?"),
        "",
        _("If not, the shared euros pay the difference."),
    ),
    "economy.benefits.independent_costs_eur": W(
        _("What insurance usually costs somebody without another job"), "eur", _("For health and care, each month.")
    ),
    "economy.shortage_bonus.enabled": W(
        _("Is there something extra for work that is missing badly?"),
        "",
        _("Only a vote of all members can switch it on, and only for a short time."),
    ),
    "economy.shortage_bonus.max_share": W(_("The highest extra for an hour"), "%"),
    "economy.shortage_bonus.max_months": W(_("How long such an extra can last"), "mo"),
    "economy.planning_rate.method": W(
        _("How hours and euros are compared"), "", _("Only for planning. Nobody can change UNIQ into euros.")
    ),
    "economy.planning_rate.fallback_eur_per_hour": W(
        _("The number for comparing them until we have sold something outside"), "eur_h"
    ),
    "economy.planning_rate.measure_months": W(_("How many months of sales are looked at for this"), "mo"),
    # --- The signs ---
    "alarms.unspent_uniq_amber_months": W(
        _("UNIQ that nobody spends: when the sign says “look at it”"),
        "mo",
        _("When they are more than members spend in so many months."),
    ),
    "alarms.unspent_uniq_red_multiple": W(
        _("UNIQ that nobody spends: when the sign says “not good”"),
        "x",
        _("So many times the number for “look at it”."),
    ),
    "alarms.shelves_amber": W(
        _("Orders in time: when the sign says “look at it”"), "%", _("When fewer orders than this come in time.")
    ),
    "alarms.shelves_red": W(
        _("Orders in time: when the sign says “not good”"), "%", _("When fewer orders than this come in time.")
    ),
    "alarms.unsold_amber": W(
        _("Things that nobody buys: when the sign says “look at it”"), "%", _("When more than this is written off.")
    ),
    "alarms.unsold_red": W(
        _("Things that nobody buys: when the sign says “not good”"), "%", _("When more than this is written off.")
    ),
    "alarms.euro_reserve_amber_months": W(
        _("Shared euros: when the sign says “look at it”"), "mo", _("When they last for less time than this.")
    ),
    "alarms.euro_reserve_red_months": W(
        _("Shared euros: when the sign says “not good”"), "mo", _("When they last for less time than this.")
    ),
    "alarms.idle_shifts_amber": W(
        _("Shifts without customers: when the sign says “look at it”"),
        "%",
        _("Only when shifts are paid: when nobody came in more than this part of the time."),
    ),
    "alarms.idle_shifts_red": W(
        _("Shifts without customers: when the sign says “not good”"),
        "%",
        _("Only when shifts are paid: when nobody came in more than this part of the time."),
    ),
    "alarms.street_price_enabled": W(
        _("Is there a sign for what people outside would give for a UNIQ?"),
        "",
        _("Members first have to decide what it looks at."),
    ),
    # --- Who can join ---
    "membership.founders_target": W(_("How many members start Unicorn together"), "p"),
    "membership.trial_months": W(_("How long nobody new can join after the start"), "mo"),
    "membership.joining_rule": W(_("Who can join")),
    "membership.min_age": W(_("How old a member has to be"), "y"),
    "membership.vouches_needed": W(_("How many members have to know a new member"), "p"),
    "membership.in_person_check": W(
        _("Does somebody meet every new member in person?"), "", _("A member who checks IDs does it once.")
    ),
    "membership.vouches_per_voucher_per_month": W(_("How many people one member can confirm in a month"), "p"),
    "membership.max_unicorn_hours_per_week": W(
        _("How many hours a member can work in a week"), "h", _("More is possible only when the colleagues decide it.")
    ),
    "membership.benefits_warning_hours_per_week": W(
        _("From how many hours a week we warn members who get money from the state"),
        "h",
        _("Because they could then get less from there."),
    ),
    # --- How we decide ---
    "governance.confirmers.size": W(_("How many members are chosen at random to decide"), "p"),
    "governance.confirmers.rule": W(_("How many of them have to say yes")),
    "governance.confirmers.deadline_hours": W(_("How long they have to answer"), "h"),
    "governance.confirmers.max_replacements": W(
        _("How often somebody else is chosen when one of them does not answer"),
        "times",
        _("After that the bigger group decides."),
    ),
    "governance.confirmers.min_member_months": W(
        _("How long somebody has to be a member before they can be chosen"),
        "mo",
        _("In the first year this does not count for the members who started Unicorn."),
    ),
    "governance.confirmers.max_draws_per_month": W(_("How often one member can be chosen in a month"), "times"),
    "governance.confirmers.break_months_per_year": W(
        _("How long a member can take a break from being chosen"), "mo", _("In a year.")
    ),
    "governance.confirmers.review_minutes": W(
        _("How much time is paid for answering"), "min", _("For each of them who answers.")
    ),
    "governance.panel.size": W(_("How many members look at it again after a “no”"), "p"),
    "governance.panel.majority": W(_("How many of this bigger group have to say yes"), "p"),
    "governance.panel.deadline_hours": W(_("How long the bigger group has to answer"), "h"),
    "governance.panel.review_minutes": W(
        _("How much time is paid for looking at it again"), "min", _("For each of them who answers.")
    ),
    "governance.petition.share": W(
        _("How many members have to sign a petition"), "%", _("Of all members who take part. Then all members vote.")
    ),
    "governance.petition.min_signatures": W(_("The fewest signatures a petition needs"), "n"),
    "governance.petition.days": W(_("How long a petition can be signed"), "d"),
    "governance.referendum.days": W(_("How long all members can vote"), "d"),
    "governance.referendum.quorum": W(_("How many members have to vote so that it counts"), "%"),
    "governance.referendum.majority": W(_("How many have to say yes when all members vote")),
    "governance.hard_frame_change.days": W(_("How long all members can vote about a basic rule"), "d"),
    "governance.hard_frame_change.quorum": W(
        _("How many members have to vote about a basic rule so that it counts"), "%"
    ),
    "governance.hard_frame_change.majority": W(_("How many have to say yes to change a basic rule")),
    "governance.mediation.mediators": W(_("How many members help with a disagreement"), "p"),
    "governance.mediation.days": W(_("How long they have to find a solution"), "d"),
    "governance.flags.hide_after_flags": W(
        _("After how many reports something is hidden"),
        "n",
        _("Reports of different members. It stays hidden until somebody has looked at it."),
    ),
    "governance.delegation.volunteer_days": W(_("How long members can offer to do what was decided"), "d"),
    "governance.delegation.max_mandate_days": W(
        _("How long somebody can be chosen to do something for all of us"), "d"
    ),
    "governance.tasks.claim_timeout_days": W(
        _("After how long a task is free again"), "d", _("When somebody took it and did not finish it.")
    ),
    "governance.council.decision_rule": W(_("How many colleagues have to say yes")),
    "governance.council.quorum": W(_("How many colleagues have to take part"), "%"),
    "governance.council.vote_days": W(_("How long colleagues can vote"), "d"),
    "governance.council.rotation_months": W(_("After how long there is a new contact person"), "mo"),
    "governance.council.hours_approval": W(
        _("Who says yes to the hours of a colleague"), "", _("Never only the colleague whose hours they are.")
    ),
    "governance.council.admission": W(_("How somebody can start to work in a workplace")),
    "governance.one_person_units.sample_share_per_month": W(
        _("How many workplaces with only one person are looked at each month"),
        "%",
        _("Another member, chosen at random, looks at the hours."),
    ),
    "governance.one_person_units.check_minutes": W(_("How much time is paid for looking at them"), "min"),
    "governance.plausibility.deviation": W(
        _("How far the paid hours can be from the usual time"), "%", _("When it is more, somebody looks at it.")
    ),
    "governance.plausibility.months": W(_("For how many months in a row it has to be like that"), "mo"),
    "governance.units.trial_months": W(_("How long a workplace counts as new"), "mo"),
    "governance.units.post_check_days": W(
        _("How long members can look at a new workplace"), "d", _("Only when something did not quite fit the plan.")
    ),
    "governance.units.dormant_after_months": W(_("After how long without work a workplace counts as quiet"), "mo"),
    "governance.units.join_forces_value_gap": W(
        _("When two workplaces are asked whether they want to work together"),
        "%",
        _("When one of them needs so much more time for the same thing."),
    ),
    "governance.units.join_forces_km": W(_("How near they have to be to each other for this"), "km"),
    "governance.ticket_limits.purchase_auto_eur": W(
        _("Up to how many euros something can be bought without asking"), "eur", _("When it fits the plan.")
    ),
    "governance.ticket_limits.purchase_confirm_max_eur": W(
        _("From how many euros on all members decide about something to buy"), "eur", _("If it is not in the plan.")
    ),
    "governance.unions.min_councils": W(_("How many workplaces can start a union"), "w"),
    "governance.unions.delegate_rotation_months": W(
        _("After how long a workplace sends somebody else to its union"), "mo"
    ),
    "governance.local.min_members": W(_("How many members have to live in a place to start a local group"), "p"),
    "governance.local.rotation_months": W(_("After how long a local group has a new contact person"), "mo"),
    "governance.assist.max_assisted_per_helper": W(_("For how many members one helper can do things"), "p"),
    "governance.assist.max_months": W(
        _("How long a helper can do things for somebody"), "mo", _("After that both have to say yes again.")
    ),
    # --- The yearly plan ---
    "plan.period_years": W(_("For how long a plan is made"), "y"),
    "plan.variants_min": W(_("The fewest plans that members can choose from"), "n"),
    "plan.variants_max": W(_("The most plans that members can choose from"), "n"),
    "plan.group_size": W(_("How many members write the plans"), "p"),
    "plan.group_share_if_small": W(_("How many members write the plans while we are few"), "%", _("Of all members.")),
    "plan.group_min": W(_("The smallest group that can write the plans"), "p"),
    "plan.experts_max": W(
        _("How many members who know a lot can give advice to this group"), "p", _("They do not decide.")
    ),
    "plan.group_hours_cap_per_week": W(
        _("How many hours a week are paid for writing the plans"), "h", _("For each member of the group.")
    ),
    "plan.vote_method": W(_("How members choose between the plans")),
    "plan.quorum_fail_extension_months": W(
        _("How long the old plan goes on when too few members vote"), "mo", _("Then all members vote again.")
    ),
    "plan.emergency_red_months": W(
        _("How long a sign has to be “not good” before the plan can be changed at once"), "mo"
    ),
    "plan.calendar.proposals_open": W(_("The first day for suggestions"), "date"),
    "plan.calendar.proposals_close": W(_("The last day for suggestions"), "date"),
    "plan.calendar.group_drawn": W(_("The day on which the members who write the plans are chosen"), "date"),
    "plan.calendar.drafting_close": W(_("The day on which the plans have to be ready"), "date"),
    "plan.calendar.comments_close": W(_("The last day to say what you think about the plans"), "date"),
    "plan.calendar.vote_open": W(_("The first day of the vote about the plans"), "date"),
    "plan.calendar.vote_close": W(_("The last day of the vote about the plans"), "date"),
    "plan.calendar.adoption": W(_("The day on which everybody knows which plan was chosen"), "date"),
    "plan.calendar.period_start": W(_("The day on which a plan starts"), "date"),
    # --- Orders, prices and deliveries ---
    "market.shortage_cap_per_member": W(
        _("How many of a thing one member can order in a month while there is too little of it"), "n"
    ),
    "market.delivery_confirm_hours": W(
        _("How long somebody can say that something was wrong with an order"),
        "h",
        _("After that it counts as arrived."),
    ),
    "market.outside_input_days": W(
        _("How much longer an order takes when something has to be bought for it first"), "d"
    ),
    "catalogue.measure_min_hours": W(
        _("After how many hours of work a price follows the time that was really needed"),
        "h",
        _("Before that it follows what the workplace has written."),
    ),
    "catalogue.measure_min_units": W(
        _("After how many finished things a price follows the time that was really needed"), "n"
    ),
    "catalogue.measure_window_months": W(_("How many months are looked at for this"), "mo"),
    "catalogue.placeholder_retire_months": W(
        _("After how long a thing that nobody makes and nobody needs is taken out of the lists"), "mo"
    ),
    "logistics.default_cover_radius_km": W(
        _("How far a new workplace delivers"), "km", _("Every workplace can change this for itself.")
    ),
    "logistics.courier_speed_kmh": W(_("How fast somebody who brings orders is on average"), "kmh"),
    "logistics.stop_minutes": W(_("How much time is counted for each stop"), "min"),
    # --- The shared euros ---
    "tradefund.max_payers_per_request": W(_("How many euro keepers can pay for one thing together"), "p"),
    "tradefund.payment_deadline_days": W(_("How long a euro keeper has to pay"), "d"),
    "tradefund.missed_after_extra_days": W(_("How much later a payment counts as missed"), "d"),
    "tradefund.reserve_target_months": W(
        _("For how long the shared euros should last"),
        "mo",
        _("Only when there are more is there more help with bills, and more tools are bought."),
    ),
    "tradefund.reserve_min_months": W(
        _("For how long the shared euros have to last at least"),
        "mo",
        _("When there are fewer, there is less help with bills, and no extra tools are bought."),
    ),
    "tradefund.loss_reserve_share": W(
        _("What is kept for losses"), "%", _("For example when something is stolen or somebody does not pay.")
    ),
    "tradefund.setaside_share_of_net": W(
        _("How much of the money from a sale outside is for everyone"),
        "%",
        _("After the part for the taxes of the seller."),
    ),
    "tradefund.holder_max_share": W(_("How much of all shared euros one member can keep at most"), "%"),
    "tradefund.base_cap_eur": W(_("What every euro keeper can keep in any case"), "eur"),
    "tradefund.reimburse_min_trust": W(
        _("From how many points somebody can buy something and get the money back"), "pts"
    ),
    "tradefund.trust.start": W(_("The points of a new euro keeper"), "pts"),
    "tradefund.trust.founders_start": W(_("The points of a euro keeper who started Unicorn"), "pts"),
    "tradefund.trust.on_time": W(_("Points for a payment in time"), "pts"),
    "tradefund.trust.monthly": W(_("Points for a month without a problem"), "pts"),
    "tradefund.trust.late": W(_("Points for a late payment"), "pts"),
    "tradefund.trust.missed": W(_("Points for a missed payment"), "pts"),
    "tradefund.trust.mismatch": W(
        _("Points when the numbers did not match"), "pts", _("And others have decided that the euro keeper was wrong.")
    ),
    "tradefund.trust_review_group_size": W(
        _("How many members decide when a euro keeper says that the points are wrong"),
        "p",
        _("All members choose them once a year."),
    ),
    "tradefund.donation_currencies": W(_("In which money somebody can donate")),
    # --- "This helps", and limits ---
    "reputation.window_months": W(_("How long a “This helps” counts"), "mo"),
    "reputation.half_life_days": W(_("After how long a “This helps” counts only half"), "d"),
    "reputation.suggest_count": W(_("How many members are named who could know the answer"), "p"),
    "reputation.max_marks_per_pair_per_month": W(
        _("How many times “This helps” from one member to another counts in a month"), "n"
    ),
    "security.tickets_per_member_per_day": W(_("How many topics one member can start in a day"), "n"),
    "security.comments_per_member_per_hour": W(_("How many comments one member can write in an hour"), "n"),
    "security.flags_per_member_per_day": W(_("How many reports one member can send in a day"), "n"),
    "security.shop_orders_per_ip_per_hour": W(
        _("How many orders can come from one internet connection in an hour"), "n", _("In the shop for people outside.")
    ),
    # --- Homes, and what we want to reach ---
    "housing.rent_uniq_per_m2": W(
        _("The rent for a square metre of a home"), "uniq", _("Each month. For later, when Unicorn has homes.")
    ),
    "housing.m2_per_member": W(_("How big a home is for each member"), "m2"),
    "housing.share_of_investment": W(_("How much of what we build is for homes"), "%"),
    "housing.max_rent_share": W(
        _("How much of their UNIQ somebody can pay for rent at most"), "%", _("Of what they have in a month after tax.")
    ),
    "targets.outside_sales_start_eur": W(
        _("How much we should sell to people outside at the start"), "eur", _("For each member, each month.")
    ),
    "targets.outside_sales_growth": W(_("How much more we should sell outside each year"), "%"),
    "targets.materials_share_of_german": W(
        _("How much material we should buy for an hour of work"), "%", _("Compared with companies in Germany.")
    ),
    "targets.tax_on_outside_sales": W(_("How much of the money from sales outside should be needed for taxes"), "%"),
    "targets.unsold_share": W(_("How many of the things made without an order may stay unsold"), "%"),
    "targets.can_live_without_job_year20": W(
        _("How many members should be able to live without another job after 20 years"), "%"
    ),
    "sectors.starter_services": W(_("Which services we suggest first")),
    "sectors.later_order": W(_("Which kinds of work come later, one after the other")),
}

CHOICES = {
    "balance_monthly": _("new every month, as much as is needed"),
    "balance_yearly": _("new once a year, as much as is needed"),
    "fixed": _("a number that the members choose"),
    "tools": _("the tools that are in the plan"),
    "goods": _("the materials for what members order"),
    "when_sold": _("when the things are sold"),
    "when_approved": _("when the colleagues have said yes to the hours"),
    "free_until_batch_start": _("until somebody has started to make it"),
    "free_until_delivery": _("until it is delivered"),
    "when_performed": _("when the service was done"),
    "planned_shifts": _("for the planned shifts, even when nobody comes"),
    "by_type": _("it depends on the kind of service"),
    "by_need": _("whoever has the hardest bills"),
    "equal": _("everybody gets the same"),
    "anytime": _("at any time"),
    "after_tools": _("when the tools in the plan are bought"),
    "measured_outside_sales": _("by what an hour of sales outside has really brought in"),
    "open": _("everybody whose identity was checked"),
    "managed": _("only as many people as Unicorn can take in"),
    "all_yes": _("all of them"),
    "all_but_one": _("all but one"),
    "majority": _("more than half"),
    "simple": _("more than say no"),
    "two_thirds": _("two out of three"),
    "consensus": _("all of them"),
    "any_other_member": _("one other colleague"),
    "two_members": _("two other colleagues"),
    "responsible_or_other": _("the contact person, or two colleagues"),
    "council_approves": _("the colleagues have to say yes"),
    "ranked_irv": _("everybody puts the plans in order, the best one first"),
    ("economy.planning_rate.method", "fixed"): _("by a fixed number"),
    ("governance.council.admission", "open"): _("everybody can start"),
}

# The places on the page of the rules, in this order. A rule belongs to the first place that fits.
SECTIONS = [
    (_("Members who are chosen at random to decide"), ("governance.confirmers.", "governance.panel.")),
    (
        _("Petitions and votes of all members"),
        ("governance.petition.", "governance.referendum.", "governance.hard_frame_change."),
    ),
    (_("The yearly plan"), ("plan.",)),
    (_("How colleagues decide together"), ("governance.council.",)),
    (_("Workplaces"), ("governance.units.", "governance.one_person_units.", "governance.plausibility.")),
    (_("Unions and local groups"), ("governance.unions.", "governance.local.")),
    (_("Who does what was decided"), ("governance.delegation.", "governance.tasks.")),
    (
        _("Disagreements, reports and helpers"),
        ("governance.mediation.", "governance.flags.", "governance.assist."),
    ),
    (_("Who can join, and how much somebody can work"), ("membership.",)),
    (_("The tax"), ("economy.flat_tax.",)),
    (
        _("How work is paid"),
        ("economy.uniq_per_hour", "economy.products.", "economy.services.", "economy.shortage_bonus."),
    ),
    (
        _("Pension and saving for later"),
        ("economy.pension.", "economy.retirement.", "economy.savings_target_months", "economy.fund1_deficit_years"),
    ),
    (_("Help with bills"), ("economy.benefits.",)),
    (_("How we share out our work"), ("economy.",)),
    (_("Orders, prices and deliveries"), ("market.", "catalogue.", "logistics.")),
    (_("The shared euros, and things to buy"), ("tradefund.", "governance.ticket_limits.")),
    (_("The signs that show how we are doing"), ("alarms.",)),
    (_("“This helps”, and what is too much"), ("reputation.", "security.")),
    (_("What we want to reach"), ("targets.", "sectors.", "housing.")),
]

# The twenty basic rules: a title and one or two sentences. The exact words are those of docs/01 (hard_frame.py).
BASIC = {
    "HF-1": (
        _("UNIQ come only from work"),
        _(
            "You get UNIQ for work. Only pensions and care can bring UNIQ too, when the plan says so. "
            "Nobody gets UNIQ for euros or for a donation."
        ),
    ),
    "HF-2": (
        _("Everybody gets the same"),
        _(
            "One hour of work is worth 1 UNIQ before tax, for everybody and for every kind of work. Only a vote of all "
            "members can give a little more for work that is missing badly, and only for a short time."
        ),
    ),
    "HF-3": (
        _("A price is working time"),
        _("The price of a thing is the working time in it. It does not go up because many people want it."),
    ),
    "HF-4": (
        _("UNIQ cannot be bought"),
        _("Nobody can buy or sell UNIQ, lend them for more UNIQ, or change them into euros."),
    ),
    "HF-5": (
        _("Your UNIQ are for you"),
        _("You use them for what you need yourself. Nobody can send UNIQ to another member."),
    ),
    "HF-6": (_("Spent UNIQ are used up"), _("When you spend UNIQ, nobody else gets them.")),
    "HF-7": (
        _("The books are open"),
        _("Everybody can look into them, and nobody can change what is written there. They do not show who you are."),
    ),
    "HF-8": (
        _("Nobody takes your UNIQ away"),
        _("They do not run out, not even when you leave. Only the tax goes off when you are paid."),
    ),
    "HF-9": (_("One tax for everybody"), _("The tax is never more than 68%.")),
    "HF-10": (_("You choose your work"), _("Unicorn only shows what is needed. Nobody can make you do it.")),
    "HF-11": (
        _("Points are only for euro keepers"),
        _(
            "The points of euro keepers only say how many euros they can keep. They change nothing about work, pay, "
            "votes or prices."
        ),
    ),
    "HF-12": (
        _("Unicorn never moves money"),
        _(
            "Unicorn never moves money and never looks into a bank account. It shows who should pay, and people say "
            "when they have paid."
        ),
    ),
    "HF-13": (
        _("One person, one vote"),
        _("Others confirm once who you are, so that nobody has two accounts."),
    ),
    "HF-14": (
        _("We protect your data"),
        _("We keep as little about you as we can, and we lock it away. You can have it deleted."),
    ),
    "HF-15": (_("People decide, not the computer"), _("The computer only makes suggestions.")),
    "HF-16": (
        _("Every decision is written down"),
        _("Everybody can read who decided, how and why."),
    ),
    "HF-17": (
        _("The law comes first"),
        _("Some work needs a licence, taxes are paid, and with every offer you see whether it is insured."),
    ),
    "HF-18": (_("No UNIQ for donations"), _("Donations are welcome, but they bring nobody any UNIQ.")),
    "HF-19": (
        _("Unicorn belongs to its members"),
        _("Everybody can read how Unicorn is made. It belongs to its members, and nobody can sell it."),
    ),
    "HF-20": (
        _("Colleagues decide together"),
        _("Where two or more people work together, they decide together, and they say yes to each other’s hours."),
    ),
}


# --- Names and values ---


def _key(rule) -> str:
    return getattr(rule, "key", rule)


def name(rule) -> str:
    """The short name of a rule. `rule` is a Parameter or its key."""
    found = RULES.get(_key(rule))
    return str(found.name) if found else (getattr(rule, "help", "") or _key(rule))


def more(rule) -> str:
    found = RULES.get(_key(rule))
    return str(found.more) if found else ""


def kind(rule) -> str:
    found = RULES.get(_key(rule))
    return found.kind if found else ""


SHARES = ("%", "pts")  # kept as 0.2, said and typed as 20


def month_day(value) -> date | None:
    """ "07-01" as a day (of a leap year, so that 29 February exists)."""
    try:
        month, day = (int(x) for x in str(value).split("-"))
        return date(2000, month, day)
    except (TypeError, ValueError):
        return None


def amount(kind, value) -> str:
    """A number with what it counts: "3 months", "20%", "17.35 euros for an hour"."""
    number = decimal(value) * 100 if kind in SHARES else decimal(value)
    n, few = plain(number), 1 if number == 1 else 2
    if kind == "eur":
        return euros(value)
    texts = {
        "%": f"{n}%",
        "pts": ngettext("%(n)s point", "%(n)s points", few),
        "mo": ngettext("%(n)s month", "%(n)s months", few),
        "d": ngettext("%(n)s day", "%(n)s days", few),
        "h": ngettext("%(n)s hour", "%(n)s hours", few),
        "min": ngettext("%(n)s minute", "%(n)s minutes", few),
        "y": ngettext("%(n)s year", "%(n)s years", few),
        "p": ngettext("%(n)s member", "%(n)s members", few),
        "w": ngettext("%(n)s workplace", "%(n)s workplaces", few),
        "times": ngettext("%(n)s time", "%(n)s times", few),
        "x": gettext("%(n)s times as much"),
        "uniq": gettext("%(n)s UNIQ"),
        "km": gettext("%(n)s km"),
        "kmh": gettext("%(n)s km in an hour"),
        "m2": gettext("%(n)s m²"),
        "eur_h": gettext("%(n)s euros for an hour"),
    }
    text = texts.get(kind, "%(n)s")
    return text if kind == "%" else text % {"n": n}


def after_field(rule) -> str:
    """The word after the field in which a new number is typed."""
    kind_of = kind(rule)
    if kind_of in ("", "n", "date"):
        return ""
    return {"eur": gettext("euros"), "%": "%"}.get(kind_of) or amount(kind_of, 2).split(" ", 1)[1]


def show(rule, value) -> str:
    """A value in words: "yes", "4 members", "1 July", "the tools that are in the plan"."""
    if value is None or value == "":
        return "–"
    if isinstance(value, bool):
        return gettext("yes") if value else gettext("no")
    if isinstance(value, list | tuple):
        return ", ".join(str(v) for v in value)
    key, kind_of = _key(rule), kind(rule)
    if kind_of == "date":
        day = month_day(value)
        return date_format(day, "j F") if day else str(value)
    if isinstance(value, str):
        words = CHOICES.get((key, value)) or CHOICES.get(value)
        if words:
            return str(words)
        try:
            Decimal(value)
        except InvalidOperation:
            return value
    return amount(kind_of, value)


def limits(rule) -> str:
    """ "from 3 to 12 members", or nothing when there is no limit."""
    low, high = getattr(rule, "min_value", None), getattr(rule, "max_value", None)
    if low is None and high is None:
        return ""
    if low is None:
        return gettext("at most %(b)s") % {"b": show(rule, high)}
    if high is None:
        return gettext("at least %(a)s") % {"a": show(rule, low)}
    if decimal(low) == decimal(high):
        return gettext("always %(a)s") % {"a": show(rule, low)}
    return gettext("from %(a)s to %(b)s") % {"a": show(rule, low), "b": show(rule, high)}


def choices(rule) -> list:
    return [(c, show(rule, c)) for c in (getattr(rule, "choices", None) or [])]


# --- Who decides ---


def who_decides(tier) -> str:
    from .services import get_param

    if tier in ("confirm", "unit"):
        n = get_param("governance.confirmers.size")
        return gettext("%(n)s members chosen at random") % {"n": n}
    return {
        "plan": gettext("all members, once a year with the plan"),
        "referendum": gettext("all members in a vote"),
        "hard": gettext("nobody: it is a basic rule"),
    }.get(tier, tier)


def how_it_changes(tier) -> str:
    """What happens after somebody has suggested a new value."""
    from .services import get_param

    numbers = {
        "n": get_param("governance.confirmers.size"),
        "yes": show("governance.confirmers.rule", get_param("governance.confirmers.rule")),
        "panel": get_param("governance.panel.size"),
    }
    if tier in ("confirm", "unit"):
        text = (
            gettext(
                "%(n)s members chosen at random look at it. How many of them have to say yes: %(yes)s. "
                "After a “no”, %(panel)s other members look at it again."
            )
            % numbers
        )
        if tier == "unit":
            text += " " + gettext("Every workplace can also decide this for itself. New workplaces start with it.")
        return text
    if tier == "plan":
        return gettext("This is decided once a year, together with the plan. All members can also vote on it earlier.")
    if tier == "referendum":
        return (
            gettext("%(n)s members chosen at random first look whether everything is clear. Then all members vote.")
            % numbers
        )
    return gettext("This is a basic rule. It can only be changed with the page “Change a basic rule”.")


# --- A suggested change, as a topic ---


def change(rule, old, new) -> str:
    """The title of a topic: "How far a new workplace delivers: 15 km instead of 10 km"."""
    text = gettext("%(name)s: %(new)s instead of %(old)s") % {
        "name": name(rule),
        "new": show(rule, new),
        "old": show(rule, old),
    }
    return text if len(text) <= 160 else gettext("%(name)s: something new") % {"name": name(rule)}


def read(rule, data):
    """The typed answer of the page (rules/_value.html) as the value that is stored. The fields depend on the rule; the
    plain `new_value` is always understood."""
    if rule.type == "list":
        if "lines" in data:
            return [line.strip() for line in data["lines"].splitlines() if line.strip()]
        return [x.strip() for x in data.get("new_value", "").split(",") if x.strip()]
    if "percent" in data:
        number = data["percent"].strip().rstrip("%").replace(",", ".")
        try:
            return plain(Decimal(number) / 100) if number else ""
        except InvalidOperation:
            return number
    if "day" in data or "month" in data:
        try:
            return date(2000, int(data.get("month") or 0), int(data.get("day") or 0)).strftime("%m-%d")
        except ValueError:
            return ""
    raw = data.get("new_value", "").strip()
    if rule.type == "bool":
        return {"1": True, "true": True, "yes": True, "on": True}.get(raw.lower(), False if raw else "")
    return raw.replace(",", ".") if rule.type in ("decimal", "int") else raw
