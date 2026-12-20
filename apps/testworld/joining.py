"""How fake people join: an account, "about you" through the same form as everyone, the contract, the portfolio.

Careful people do it in one sitting. Lazy people stop half-way and come back another day, leave fields empty, slip
on the keys or type the date the German way; the form refuses what it refuses, and some of them give up. People who
vanish stop at a stage of their own and never come back.
"""

from django.utils.translation import gettext as _

from . import people, trades
from .engine import chance, who

STAGES = ("new", "account", "about", "member")


def _identity_number(person):
    return person.twin_of.number if person.twin_of_id else person.number


def advance(ctx, person):
    """One sitting: as many joining stages as this person goes through today."""
    for _sitting in range(3):
        if person.stage == "member" or person.notes.get("gone"):
            break
        before = person.stage
        {"new": sign_up, "account": about_you, "about": contract}[person.stage](ctx, person)
        if person.notes.get("stops_at") == person.stage:  # people who vanish stop here for good
            person.notes["gone"] = True
            break
        if person.stage == before or (person.lazy and chance(ctx, 0.5)):
            break
    if person.stage == "member" and not person.notes.get("portfolio") and not person.notes.get("gone"):
        portfolio(ctx, person)


def sign_up(ctx, person):
    from apps.members.models import User

    email = people.email_for(ctx.world.seed, _identity_number(person), twin=bool(person.twin_of_id))
    user = ctx.act(
        person,
        "sign_up",
        lambda: User.objects.create_user(email),
        ok=_("Test person %(n)s signed up with an email address.") % {"n": person.number},
        what=_("sign up"),
    )
    if user is not None:
        person.user = user
        person.stage = "account"


def _about_data(ctx, person):
    """What the person types into "about you". Lazy people make mistakes on their first try."""
    rng = ctx.rng
    number = _identity_number(person)
    me = people.identity(ctx.world.seed, number)
    # How a person writes their name, date and phone is a habit: a second sign-up types them the same way.
    habits = people.habits(ctx.world.seed, number)
    careless = person.twin_of.lazy if person.twin_of_id else person.lazy
    data = {
        "display_name": people.display_name(me, person.lazy, rng),
        "country": me.country,
        "currency": me.currency,
        "postcode": me.postcode,
        "legal_name": me.legal_name,
        "birth_date": me.birth_date.isoformat(),
        "phone": me.phone if habits.random() < 0.6 else "",
        "receives_benefits": "on" if habits.random() < 0.08 else "",
    }
    if careless:
        if habits.random() < 0.3:
            data["legal_name"] = me.first.lower()  # only the first name, small
        if data["phone"] and habits.random() < 0.2:
            data["phone"] = me.phone[:-3]  # a digit or three missing
        if habits.random() < 0.05:  # a wrong year that the form cannot catch
            data["birth_date"] = me.birth_date.replace(year=me.birth_date.year - 100).isoformat()
    first_try = not person.notes.get("about_tries")
    if person.lazy:
        if rng.random() < 0.5:
            data["postcode"] = people.lazy_postcode(me, rng)  # accepted: the form cannot know
        if first_try and rng.random() < 0.5:  # refused by the form; fixed on the next try
            mistake = rng.choice(["country", "currency", "birth_date", "display_name"])
            data[mistake] = {
                "country": rng.choice(["Germany", "D", "Deutschland"]),
                "currency": rng.choice(["€", "Euro", "E"]),
                "birth_date": me.birth_date.strftime("%d.%m.%Y"),
                "display_name": "",
            }[mistake]
    return data


def about_you(ctx, person):
    from apps.members import services as member_services
    from apps.members.forms import AboutYouForm

    form = AboutYouForm(_about_data(ctx, person))
    person.notes["about_tries"] = person.notes.get("about_tries", 0) + 1
    if not form.is_valid():
        errors = "; ".join(f"{field}: {' '.join(messages)}" for field, messages in form.errors.items())
        ctx.record(
            person,
            "about_you",
            "refused",
            _("Test person %(n)s filled in 'about you'. The form said: %(why)s") % {"n": person.number, "why": errors},
        )
        if person.notes["about_tries"] >= 3 or chance(ctx, 0.3):
            person.notes["gone"] = True
            person.stage = "gave_up"
            ctx.record(person, "gave_up", "ok", _("Test person %(n)s gave up joining.") % {"n": person.number})
        return
    member = ctx.act(
        person,
        "about_you",
        lambda: member_services.create_member_from_about(person.user, form.cleaned_data),
        ok=lambda m: (
            _("%(who)s told Unicorn about themselves (%(number)s).") % {"who": m.display_name, "number": m.number}
        ),
        what=_("fill in 'about you'"),
    )
    if member is not None:
        person.member = member
        person.stage = "about"


def contract(ctx, person):
    from apps.members import services as member_services
    from apps.members.models import ContractTemplate

    template = ContractTemplate.objects.filter(kind="membership", is_current=True).first()
    member = person.member

    def sign():
        if template is None:
            raise ValueError(_("There is no membership contract to sign."))
        member_services.sign(member, template, "click")
        member.refresh_from_db()
        return member

    signed = ctx.act(
        person,
        "contract",
        sign,
        ok=lambda m: (
            (
                _("%(who)s signed the contract and is a member now.")
                if m.status == "member"
                else _("%(who)s signed the contract and waits to be verified.")
            )
            % {"who": who(person)}
        ),
        what=_("sign the membership contract"),
    )
    if signed is not None:
        person.stage = "member"


def portfolio(ctx, person):
    """Skills and hours a week. Lazy people often skip it, or write something vague or impossible."""
    from apps.members import services as member_services

    person.notes["portfolio"] = "done"
    rng = ctx.rng
    if person.lazy and rng.random() < 0.6:
        person.notes["portfolio"] = "skipped"
        return
    trade = trades.BY_KEY.get(person.trade)
    member = person.member

    def fill():
        if trade is not None:
            name = (
                trade.skill
                if not person.lazy
                else rng.choice([trade.skill, "stuff", "everything", trade.skill.lower()])
            )
            member_services.add_skill(member, name, rng.choice(["learning", "able", "able", "expert"]))
        if rng.random() < 0.3:
            member_services.add_skill(member, rng.choice(["Cooking", "Driving", "Languages", "First aid", "Sewing"]))
        hours = {"worker": (6, 25), "buyer": (1, 5), "civic": (2, 8), "holder": (2, 10), "vanisher": (0, 2)}[
            person.kind
        ]
        week = rng.randint(*hours)
        if person.lazy and rng.random() < 0.2:
            week = rng.choice([0, 80, 120])  # nothing, or more hours than a week can hold
        member_services.set_availability(member, week)
        return week

    ctx.act(
        person,
        "portfolio",
        fill,
        ok=lambda week: _("%(who)s filled in the portfolio (%(h)s hours a week).") % {"who": who(person), "h": week},
        what=_("fill in the portfolio"),
    )
