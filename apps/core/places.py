"""The five places and every page behind them, each with a line that explains it (owner, 2026-12-25, P15.T31).

The menu, the back link, the lists "Also here" and the page "Everything in Unicorn" are all made from this list, so a
page cannot get lost: a test compares it with the addresses of the app. `words` are other words people may search for,
the book's words among them (docs/10).
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

HOME, MARKET, WORK, DECIDE, ME = "home", "market", "work", "decide", "me"

# place -> (its name in the menu, the page it opens, its picture)
PLACES = {
    HOME: (_("Home"), "core:home", "home"),
    MARKET: (_("Market"), "market:index", "market"),
    WORK: (_("My work"), "core:work", "work"),
    DECIDE: (_("Decide"), "core:decide", "decide"),
    ME: (_("Me"), "members:my_account", "me"),
}
LINES = {
    HOME: _("What waits for you, and what you want to do."),
    MARKET: _("Find help and things that members make."),
    WORK: _("What you offer, what you have to do, and your hours."),
    DECIDE: _("Questions, ideas and votes: how we run Unicorn together."),
    ME: _("Your account, your UNIQ and your messages."),
}


@dataclass(frozen=True)
class Page:
    place: str
    name: str  # the address name: "market:needs"
    title: str
    line: str
    icon: str = "next"
    who: str = "all"  # all, member (somebody who has joined), verified, helper (identity helper), founder
    words: str = ""  # other words people may look for
    main: bool = False  # shown first at its place; the rest is under "Show more"


PAGES = [
    # --- Market
    Page(MARKET, "market:my_orders", _("What I ordered and booked"),
         _("See where it is, confirm it, or report a problem."),
         "box", "member", "orders bookings buy cancel standing order review", True),
    Page(MARKET, "market:needs", _("What people are looking for"),
         _("Things and help that are missing, and places that look for people."),
         "search", "all", "needs board wanted demand missing", True),
    Page(MARKET, "market:my_messages", _("My messages"),
         _("What you and others wrote to each other about an offer."),
         "message", "member", "chat conversation ask the provider", True),
    Page(MARKET, "units:list", _("Workplaces"),
         _("Everyone who offers something, alone or together."),
         "people", "all", "units groups join"),
    Page(MARKET, "logistics:pickup_points", _("Pickup points"),
         _("Places where you can collect what you ordered."),
         "pin", "all", "delivery parcel collect courier"),
    Page(MARKET, "outside:shop", _("The shop for everyone"),
         _("What people outside Unicorn can buy with euros."),
         "euro", "all", "outside customers euros sell"),
    Page(MARKET, "outside:consumer_info", _("Information for people who are not members"),
         _("Their rights when they buy from us: returns, contact, delivery."),
         "book", "all", "withdrawal consumer law"),
    # --- My work
    Page(WORK, "catalogue:offer_work", _("Offer my work"),
         _("Say what you can do or make for others, in six small steps."),
         "plus", "member", "offer service product sell publish recipe add market", True),
    Page(WORK, "units:my_hours", _("Enter my hours"),
         _("Write down how long you worked, so that it is counted."),
         "clock", "verified", "timer work time hours record", True),
    Page(WORK, "units:my_totals", _("My hours so far"),
         _("How much you worked, by month and by place."),
         "calendar", "member", "totals months report", True),
    Page(WORK, "units:list", _("Workplaces"),
         _("Yours first, then all others. Here you can ask to join one."),
         "people", "all", "units join group", True),
    Page(WORK, "units:open", _("Open a workplace for several people"),
         _("For a group that makes things or helps others together."),
         "plus", "verified", "open a unit new unit bakery"),
    Page(WORK, "market:sell", _("Sell something in person"),
         _("The buyer scans a picture with their phone and pays with UNIQ."),
         "market", "verified", "qr code sale"),
    Page(WORK, "tasks:list", _("Small tasks that anyone can take"),
         _("Help with what members decided, and get your hours for it."),
         "check", "verified", "tasks mandate volunteer"),
    Page(WORK, "members:portfolio", _("What I can do"),
         _("Your skills, licences and free times, for others to see."),
         "pen", "member", "portfolio skills licence cv availability"),
    Page(WORK, "tradefund:purchase_list", _("Things from a shop"),
         _("What you asked for, and what you can buy for others."),
         "euro", "member", "purchase request buy outside trade fund material"),
    Page(WORK, "tradefund:purchase_new", _("Ask for something from a shop"),
         _("When your work needs a thing that nobody in Unicorn makes."),
         "plus", "verified", "purchase request buy outside trade fund"),
    Page(WORK, "outside:seller", _("Sell to people outside Unicorn"),
         _("Sell your products for euros. A part goes to everyone."),
         "euro", "member", "seller profile invoice outside customers tax"),
    # --- Decide
    Page(DECIDE, "tickets:new", _("Ask, suggest or complain"),
         _("Write what is on your mind. Other members answer or decide."),
         "pen", "verified", "new ticket question idea proposal complaint", True),
    Page(DECIDE, "tickets:list", _("What members talk about"),
         _("All questions, ideas and decisions."),
         "message", "all", "tickets discussion topics", True),
    Page(DECIDE, "votes:list", _("Votes of all members"),
         _("Every member has one vote."),
         "check", "all", "referendum petition ballot", True),
    Page(DECIDE, "plan:home", _("The plan for the year"),
         _("What we want to make and buy together this year."),
         "calendar", "all", "yearly plan budget investments", True),
    Page(DECIDE, "tickets:mediation_new", _("Help with a disagreement"),
         _("Three members help you and the other side to agree."),
         "people", "verified", "mediation dispute conflict"),
    Page(DECIDE, "plan:propose", _("Suggest something for the plan"),
         _("What should we make, buy or learn next year?"),
         "bulb", "verified", "plan proposal"),
    Page(DECIDE, "votes:check", _("Was my vote counted?"),
         _("Check it with the code you got after voting."),
         "check", "all", "receipt ballot"),
    Page(DECIDE, "bodies:index", _("Groups that help others"),
         _("Unions of workplaces, local groups and groups of customers."),
         "people", "all", "unions councils consumers local council"),
    Page(DECIDE, "bodies:union_new", _("Start a union of workplaces"),
         _("For workplaces of the same trade that want to help each other."),
         "plus", "verified", "union"),
    Page(DECIDE, "bodies:local_new", _("Start a local group"),
         _("For everything that concerns your town or area."),
         "pin", "verified", "local council"),
    Page(DECIDE, "bodies:consumer_new", _("Start a group of customers"),
         _("For people who use the same things and want them to be good."),
         "plus", "verified", "consumer council"),
    Page(DECIDE, "bodies:nominations", _("Asked to advise on the plan"),
         _("If a union named you as somebody who knows a lot about a trade."),
         "bulb", "member", "expert nomination"),
    Page(DECIDE, "rules:index", _("The rules"),
         _("How Unicorn works, and which rules members can change."),
         "book", "all", "defaults parameters hard frame"),
    Page(DECIDE, "tickets:hard_frame_new", _("Change a basic rule"),
         _("The basic rules can only be changed by a vote of all members."),
         "lock", "verified", "hard frame rule referendum"),
    Page(DECIDE, "ledger:open_books", _("The open books"),
         _("Everyone can see how many hours were worked and used."),
         "book", "all", "accounts ledger transparency tax fund"),
    Page(DECIDE, "macro:on_track", _("Are we on the right track?"),
         _("The signs that show whether our plan works."),
         "eye", "all", "on track warning lights inflation"),
    Page(DECIDE, "catalogue:io_table", _("How everything is made"),
         _("What each thing needs, open for everyone to look at."),
         "box", "all", "input-output table recipes open data csv"),
    Page(DECIDE, "tradefund:public", _("The shared euros"),
         _("How much there is and what it was used for."),
         "euro", "all", "trade fund money"),
    # --- Me
    Page(ME, "ledger:my_uniq", _("My UNIQ"),
         _("How many you have, and where they came from."),
         "clock", "member", "balance account statement", True),
    Page(ME, "tickets:notifications", _("News for me"),
         _("Everything Unicorn told you."),
         "bell", "member", "notifications bell", True),
    Page(ME, "macro:my_world", _("My job outside Unicorn"),
         _("You can say whether you have one. Nobody else sees it."),
         "work", "member", "my world capitalist job wage statistics"),
    Page(ME, "ledger:retirement", _("Save for later"),
         _("Put UNIQ aside for the time when you no longer work."),
         "lock", "verified", "retirement account savings pension"),
    Page(ME, "macro:retirement_payout", _("Get my saved UNIQ back, month by month"),
         _("For the time after you stop working."),
         "calendar", "verified", "retirement payout pension plan"),
    Page(ME, "tradefund:benefits", _("Help with my bills"),
         _("The shared euros can help with rent, insurance or food."),
         "heart", "member", "benefits basic bills rent support euros"),
    Page(ME, "tradefund:become_holder", _("Become a euro keeper"),
         _("Keep a part of the shared euros in your bank account."),
         "euro", "member", "holder trade fund bank account"),
    Page(ME, "tradefund:mine", _("The euros I keep"),
         _("For euro keepers: how much it is, and what to do with it."),
         "euro", "member", "holding holder"),
    Page(ME, "tradefund:trust", _("How much I may keep"),
         _("For euro keepers: how many of the shared euros, and why."),
         "eye", "member", "trust rating cap"),
    Page(ME, "tradefund:pay_list", _("Payments with the shared euros"),
         _("What you have to pay, and what should arrive."),
         "euro", "member", "payment request transfer iban"),
    Page(ME, "tradefund:donate", _("Make a donation"),
         _("Give something to the shared euros."),
         "heart", "all", "donate donation"),
    Page(ME, "tradefund:my_donations", _("Donations to my account"),
         _("For euro keepers: say when a donation has arrived."),
         "heart", "member", "donations receipt"),
    Page(ME, "members:vouch", _("Confirm that I know someone"),
         _("Help a new person to become a member."),
         "people", "verified", "vouch new member verification"),
    Page(ME, "members:identity_check", _("Check somebody's ID"),
         _("For the members who meet new people in person."),
         "eye", "helper", "identity helper in-person check"),
    Page(ME, "members:assist", _("Do things for somebody else"),
         _("Help a member who does not use a computer."),
         "heart", "member", "assist on behalf helper"),
    Page(ME, "members:done_for_me", _("What a helper did for me"),
         _("Everything that somebody did in your name."),
         "eye", "member", "assist on behalf"),
    Page(ME, "members:join_next", _("What is still missing"),
         _("What has to happen before you are a full member."),
         "check", "member", "verification applicant steps"),
    Page(ME, "account_email", _("My email address"),
         _("Change the address you log in with."),
         "message", "member", "email login"),
    Page(ME, "mfa_index", _("Log in with my face or finger"),
         _("Set up your phone or computer, so that you need no code."),
         "lock", "member", "passkey security recovery codes login"),
    Page(ME, "members:contract", _("The contract"),
         _("What you and Unicorn promise each other."),
         "book", "all", "membership contract sign"),
    Page(ME, "core:privacy", _("What we know about you"),
         _("What we keep, why, and who sees it."),
         "lock", "all", "privacy data protection gdpr"),
    Page(ME, "core:terms", _("Terms of use"),
         _("The rules for using these pages."),
         "book", "all", "terms conditions"),
    Page(ME, "core:imprint", _("Who runs this site"),
         _("The association and how to reach it."),
         "help", "all", "imprint contact address"),
    Page(ME, "core:third_party", _("Work by others that we use"),
         _("Programs, letters and data that Unicorn is built with."),
         "book", "all", "third-party licences open source"),
    Page(ME, "members:leave", _("Leave Unicorn"),
         _("You keep your UNIQ and can still use them."),
         "out", "member", "leave quit former member"),
    Page(ME, "members:delete", _("Delete my account"),
         _("Remove your personal data for good."),
         "out", "member", "delete erase account"),
    Page(ME, "members:launch", _("Start Unicorn"),
         _("For the founders, once at the beginning."),
         "check", "founder", "launch founders"),
    Page(ME, "account_logout", _("Log out"),
         _("Leave these pages on this phone or computer."),
         "out", "member", "logout sign out"),
]  # fmt: skip

_BY_NAME: dict = {}
for _page in PAGES:
    _BY_NAME.setdefault(_page.name, _page)

# Where a page belongs when it is not in the list itself (one order, one topic, one vote ...).
_PLACE_OF = {
    "market:work": WORK, "market:work_action": WORK, "market:sale": WORK, "market:unit_reviews": WORK,
    "tradefund:purchase_detail": WORK,
    "units:list": WORK, "units:unit": MARKET, "units:confirm_served": HOME,
    "catalogue:recipe": WORK, "catalogue:change_input": WORK, "catalogue:add_input": WORK,
    "catalogue:offer_change": WORK, "catalogue:offer_change_part": WORK, "catalogue:offer_take_out": WORK,
    "catalogue:offer_step": WORK, "catalogue:offer_done": WORK, "catalogue:join_forces": WORK,
    "ledger:my_uniq_csv": ME,
}  # fmt: skip
_PLACE_OF_APP = {
    "market": MARKET, "catalogue": MARKET, "logistics": MARKET, "outside": MARKET,
    "units": WORK, "tasks": WORK,
    "tickets": DECIDE, "votes": DECIDE, "plan": DECIDE, "bodies": DECIDE, "rules": DECIDE, "macro": DECIDE,
    "ledger": ME, "members": ME, "tradefund": ME, "privacy": ME, "reputation": ME,
}  # fmt: skip


def place_of(match) -> str:
    """The place a page belongs to, from its address. Empty for pages that belong nowhere (logging in, the admin)."""
    if match is None:
        return ""
    name = match.view_name or ""
    for place, (_title, main, _icon) in PLACES.items():
        if name == main:
            return place
    if name in _PLACE_OF:
        return _PLACE_OF[name]
    if name in _BY_NAME:
        return _BY_NAME[name].place
    return _PLACE_OF_APP.get(name.partition(":")[0], "")


def _may_open(page, member) -> bool:
    """Whether the page is of any use to this person. The page itself checks again."""
    if page.who == "all":
        return True
    if member is None:
        return False
    if page.name == "members:join_next":
        return member.status == "applicant"
    if page.who == "member":
        return True
    if page.who == "helper":
        return member.status == "member" and member.is_identity_helper
    if page.who == "founder":
        return member.is_founder
    return member.status == "member"


def pages_for(member, place=None, main=None) -> list:
    """The pages this person can use, of one place or of all."""
    return [
        p
        for p in PAGES
        if (place is None or p.place == place) and (main is None or p.main == main) and _may_open(p, member)
    ]


def for_visitor(place) -> str:
    """Where a page is found by somebody who has not logged in: they have no "My work" and no "Me"."""
    return {WORK: MARKET, ME: HOME}.get(place, place)


def everything(member) -> list:
    """All places with their pages, for "Everything in Unicorn": [(title, line, icon, address name, pages)]."""
    result = []
    for place, (title, name, icon) in PLACES.items():
        if place == HOME or (place == WORK and member is None):
            continue
        line = LINES[place]
        if place == ME and member is None:
            title, line, icon, name = _("About Unicorn"), _("Who runs it, and the rules for using it."), "book", ""
        result.append((title, line, icon, name, pages_for(member, place)))
    return result


def matches(page, q) -> bool:
    """Whether every word that was typed is found in the page's name, its line or its other words."""
    text = f"{page.title} {page.line} {page.words}".casefold()
    return all(word in text for word in q.casefold().split())
