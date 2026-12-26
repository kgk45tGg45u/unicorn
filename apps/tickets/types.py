"""The ticket types (docs/05 section 2).

Changing a type's decision method is a referendum matter (docs/05).
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class TicketType:
    key: str
    label: str
    method: str  # none | auto | council | confirmers | panel | referendum | plan | mediation
    action: str | None = None  # what the app does on approval (apps/tickets/actions.py)
    reject_action: str | None = None  # what the app does when the ticket is finally rejected
    confirmers: int | None = None  # seats; None = governance.confirmers.size
    needs_brief: bool = False  # a brief and a check question are required
    creatable: bool = True  # shown in the "New ticket" form (internal types are made by the app)
    unit_scope: bool = False  # the member must name a unit
    noun: str = ""  # what it is called once it is there; the label says what somebody wants to do
    line: str = ""  # one sentence that says what it is for, for the types a member can start
    icon: str = "message"
    place: str = "decide"  # where the page for a new topic lists it: "say" comes first, "decide" behind "Show more"


_T = TicketType

TYPES: dict[str, TicketType] = {
    t.key: t
    for t in [
        _T(
            "question",
            _("Ask a question"),
            "none",
            noun=_("Question"),
            line=_("Somebody knows the answer."),
            icon="help",
            place="say",
        ),
        _T(
            "idea",
            _("Share an idea"),
            "none",
            noun=_("Idea"),
            line=_("Others say what they think about it."),
            icon="bulb",
            place="say",
        ),
        _T(
            "complaint",
            _("Make a complaint"),
            "none",
            noun=_("Complaint"),
            line=_("When something is not right."),
            icon="message",
            place="say",
        ),
        _T(
            "open_unit",
            _("Open a workplace"),
            "auto",
            noun=_("A new workplace"),
            action="open_unit",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "close_unit",
            _("Close a workplace"),
            "council",
            noun=_("Closing a workplace"),
            action="close_unit",
            unit_scope=True,
            line=_("The colleagues who work there decide."),
            icon="work",
        ),
        _T(
            "join_forces",
            _("Join two workplaces"),
            "council",
            noun=_("Joining two workplaces"),
            unit_scope=True,
            line=_("When two of them do the same, or need each other."),
            icon="people",
        ),
        _T("council_decision", _("A decision of colleagues"), "council", unit_scope=True, creatable=False),
        _T(
            "hours_review",
            _("Look at the numbers of a workplace"),
            "confirmers",
            action="hours_confirm",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "purchase",
            _("Buy something from a shop"),
            "auto",
            noun=_("Something from a shop"),
            action="create_payment_requests",
            reject_action="purchase_rejected",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "benefit_claim",
            _("Help with somebody's bills"),
            "confirmers",
            action="start_benefit",
            reject_action="benefit_rejected",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "guarantee_claim",
            _("Somebody had too little for what they need"),
            "confirmers",
            action="start_guarantee",
            reject_action="guarantee_rejected",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "pension_unable_to_work",
            _("Too ill to work"),
            "confirmers",
            action="recognise_unable_to_work",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "recognised_month",
            _("A month of care or illness"),
            "confirmers",
            action="record_active_month",
            confirmers=1,
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "parameter_change",
            _("Change a rule"),
            "confirmers",
            noun=_("Changing a rule"),
            action="change_parameter",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "plan_proposal",
            _("Suggest something for the plan"),
            "plan",
            noun=_("Suggestion for the plan"),
            line=_("What should we make, buy or learn next year?"),
            icon="calendar",
        ),
        _T(
            "plan_adoption",
            _("The plan for the year"),
            "none",
            action="adopt_plan",
            reject_action="plan_vote_failed",
            creatable=False,
        ),
        _T("plan_group", _("The group that writes the plan"), "none", creatable=False),
        _T("plan_hearing", _("Talk about it before something is closed"), "none", creatable=False),
        _T(
            "plan_emergency",
            _("An urgent change of the plan"),
            "confirmers",
            action="apply_emergency",
            confirmers=4,
            creatable=False,
        ),
        _T(
            "flag",
            _("A report"),
            "confirmers",
            action="flag_remove",
            reject_action="flag_keep",
            creatable=False,
        ),
        _T(
            "flag_contest",
            _("Look at a report again"),
            "panel",
            action="flag_keep",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "mediation",
            _("Help with a disagreement"),
            "mediation",
            action="mediation_decided",
            reject_action="mediation_decided",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "delegate",
            _("Find somebody who does something for all of us"),
            "confirmers",
            noun=_("Somebody is needed"),
            needs_brief=True,
            line=_("For example somebody who signs a contract for all of us."),
            icon="people",
        ),
        _T(
            "delegate_choice",
            _("Choose who does it"),
            "confirmers",
            noun=_("Who does it?"),
            action="give_mandate",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "mandate_report",
            _("Has it been done well?"),
            "confirmers",
            action="approve_report",
            reject_action="report_rejected",
            confirmers=1,
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "revoke_mandate",
            _("Somebody else should do it"),
            "confirmers",
            action="revoke_mandate",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "task_check",
            _("Is a task done?"),
            "confirmers",
            action="confirm_task",
            confirmers=1,
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "task_list",
            _("Make a list of tasks"),
            "confirmers",
            noun=_("List of tasks"),
            action="create_tasks",
            needs_brief=True,
            line=_("Things that have to be done. Everybody can take one."),
            icon="check",
        ),
        _T(
            "union_join",
            _("Join a union of workplaces"),
            "council",
            noun=_("Joining a union of workplaces"),
            action="union_join",
            unit_scope=True,
            creatable=False,
        ),
        _T(
            "union_leave",
            _("Leave a union of workplaces"),
            "council",
            noun=_("Leaving a union of workplaces"),
            action="union_leave",
            unit_scope=True,
            creatable=False,
        ),
        _T(
            "local_council_open",
            _("Start a local group"),
            "confirmers",
            noun=_("A new local group"),
            action="open_local_council",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "local_decision",
            _("A decision for one area"),
            "confirmers",
            action="local_decision",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "poll",
            _("Ask all members"),
            "referendum",
            noun=_("Question to all members"),
            line=_("All members vote on your question."),
            icon="decide",
        ),
        _T(
            "referendum_request",
            _("Ask for a vote of all members"),
            "none",
            noun=_("Wish for a vote of all members"),
            line=_("When enough members sign it, all of them vote."),
            icon="pen",
        ),
        _T(
            "hard_frame_change",
            _("Change a basic rule"),
            "confirmers",
            noun=_("Changing a basic rule"),
            action="await_release",
            needs_brief=True,
            creatable=False,
        ),
        # Internal types, made by the app for earlier flows.
        _T(
            "verify_licence",
            _("Look at a licence"),
            "confirmers",
            action="verify_licence",
            reject_action="reject_licence",
            confirmers=2,
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "one_person_check",
            _("Look at the hours of somebody who works alone"),
            "confirmers",
            action="hours_confirm",
            confirmers=1,
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "hours_check",
            _("Look at hours that were written down"),
            "confirmers",
            action="approve_hand_hours",
            reject_action="reject_hand_hours",
            confirmers=2,
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "trust_review",
            _("A euro keeper says that something is wrong"),
            "confirmers",
            action="annul_trust_event",
            confirmers=3,
            needs_brief=True,
            creatable=False,
        ),
        _T("audit_failure", _("Something is wrong in the books"), "confirmers", needs_brief=True, creatable=False),
        _T("restore_overdue", _("The safety copies were not tested"), "confirmers", needs_brief=True, creatable=False),
        _T(
            "post_check_unit",
            _("Look at a new workplace"),
            "confirmers",
            reject_action="pause_unit",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "duplicate_suspected",
            _("Do two accounts belong to one person?"),
            "confirmers",
            action="suspend_member",
            needs_brief=True,
            creatable=False,
        ),
        _T(
            "offer_red_check",
            _("Look at an offer before it is in the market"),
            "confirmers",
            action="publish_offer",
            needs_brief=True,
            creatable=False,
        ),
    ]
}

METHODS = ("none", "auto", "council", "confirmers", "panel", "referendum", "plan", "mediation")
SCOPES = ("unit", "union", "local", "all")
STATUSES = (
    "draft",
    "open",
    "confirming",
    "panel",
    "petition",
    "referendum",
    "approved",
    "rejected",
    "in_action",
    "done",
    "withdrawn",
    "expired",
)
FINAL = ("approved", "rejected", "done", "withdrawn", "expired")


def creatable_types():
    return [t for t in TYPES.values() if t.creatable]


def starts(place) -> list[TicketType]:
    """What a member can start, in the order of the page: "say" or "decide"."""
    order = (
        "question idea complaint poll referendum_request task_list delegate plan_proposal close_unit join_forces"
    ).split()
    return sorted((t for t in creatable_types() if t.place == place), key=lambda t: order.index(t.key))
