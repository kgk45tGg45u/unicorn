"""Prepared sentences for the fake people's words (the owner chose these over an AI, 2026-12-20).

They are picked and mixed at random. Lazy people's words go through `sloppy()`: no capitals, no full stop, a typo.
"""

from .people import typo

QUESTIONS = [
    ("How do I get my first UNIQ?", "I joined last week and my account says 0. How do the first hours get paid?"),
    ("Can I offer two different services?", "I repair bikes but I can also teach guitar. Do I need two units?"),
    ("Who pays for the materials?", "My service needs shampoo and towels. Where do the euros for them come from?"),
    ("What happens if a customer does not come?", "I waited an hour and nobody came. Do I get anything for it?"),
    ("How long does a ticket take?", "I opened a ticket three days ago and nothing happened. Is that normal?"),
    ("Can I see what others need?", "I want to start something useful. Where do I see what people are missing?"),
    ("Why is my unit only on trial?", "My unit says 'trial'. What does that mean and when does it end?"),
    ("How does the flat tax work?", "I got 0.80 UNIQ for one hour. Where did the rest go?"),
    ("Can former members still buy?", "My friend wants to leave but has UNIQ left. Can she still use them?"),
    ("How do I become a holder?", "I could keep some euros for the group. What do I have to do?"),
    ("Is there a pickup point near Neukölln?", "Picking up bread across town takes long. Is there something closer?"),
    ("Do I need insurance for dog walking?", "The form asks about insurance. Which one do I need?"),
]
IDEAS = [
    ("A repair day every month", "Let us meet once a month and repair things together. I can bring tools."),
    ("Shared tool library", "Many of us own drills and ladders. Let us lend them inside Unicorn."),
    ("Welcome calls for new members", "New people get lost. A short call in the first week would help a lot."),
    ("Bulk buying of flour", "Bakers could buy flour together from one mill. It is cheaper and less driving."),
    ("Language café on Sundays", "An open table where people practise German and English together."),
    ("Map of all units", "A map would show what is near me. The list is long and hard to read."),
    ("Weekly market stand", "We could sell our products together at a weekly market to outside customers."),
    ("Childcare during meetings", "Parents cannot come to meetings. Someone could look after the kids meanwhile."),
    ("Cargo bike for deliveries", "One cargo bike for the group would make deliveries in Berlin much easier."),
    ("Training for new confirmers", "A short guide on how to read a brief before voting would help."),
]
COMPLAINTS = [
    ("Booking was cancelled twice", "My haircut was cancelled twice on the same day. That is not okay."),
    ("Bread was not ready", "I came to pick up my bread and it was not ready. Nobody told me."),
    ("Too many notifications", "I get a note for every little thing. Can I get fewer?"),
    ("The check question was confusing", "The question about the brief had two answers that both looked right."),
    ("Nobody answers in my unit", "I asked to join a unit two weeks ago and nobody answered."),
    ("Prices look wrong", "The price of the jam seems too high for the work in it. Is the recipe right?"),
    ("Hours not approved", "My hours from last week are still waiting. My council is not reacting."),
    ("A provider did not show up", "I booked garden help and nobody came, but it says performed."),
]
POLLS = [
    ("Should meetings be online or in person?", "Some of us cannot travel. Let us ask everyone what they prefer."),
    ("Saturday or Sunday for the repair day?", "We need one day that suits most people."),
    ("Should we open a second pickup point?", "The first one is far for people in the south."),
    ("More products or more services first?", "What should Unicorn grow first?"),
]
PLAN_PROPOSALS = [
    ("Buy a second oven for the bakery", "Two bakers share one oven. A second one doubles the bread we can make."),
    ("A sewing machine for the clothes repair", "With a good machine, repairs take half the time."),
    ("Rent a small workshop room", "Many units work at home. A shared room would help woodwork and repairs."),
    ("Focus on care services next year", "Many older members ask for visits and help. Let us make it a focus."),
    ("Tools before goods", "Let us spend the first euros on tools that make more hours possible."),
]

COMMENTS_AGREE = [
    "I agree, this would help a lot.",
    "Yes, good idea. I would join.",
    "Same here, I had the same problem.",
    "Thank you for bringing this up.",
    "Count me in. I can help on weekends.",
    "This makes sense to me.",
    "Good point. We should try it for a month and see.",
    "I support this.",
    "I can bring my own tools for this.",
    "Let us do it.",
    "+1, I asked myself the same.",
    "Very useful, thanks for writing it down.",
]
COMMENTS_DISAGREE = [
    "I am not sure. Who will do the work?",
    "I think this costs more hours than it saves.",
    "We should first finish what we started.",
    "Not now, maybe next year.",
    "I see the point, but the plan has other priorities.",
    "This should be decided by the units who do the work.",
    "I would rather spend the euros on tools.",
    "Sounds nice, but nobody has time for it right now.",
]
COMMENTS_ASK = [
    "How many hours would that take?",
    "Who would be responsible for it?",
    "Is there something like this already?",
    "Which units would this affect?",
    "Does this need euros from the trade fund?",
    "Can you say a bit more about how it would work?",
    "What happens if nobody signs up?",
]
COMMENTS_OFF_TOPIC = [
    "By the way, does anyone have a ladder to lend?",
    "Is anyone going to the meeting on Thursday?",
    "Sorry, wrong ticket.",
    "Hello everyone, I am new here!",
    "Where do I change my postcode?",
]
ANSWERS = [
    "Thanks, that answers my question.",
    "I asked in my unit and they said the same.",
    "It worked now, thank you.",
    "Good to know, I did not find it on the page.",
    "Okay, I will try again next week.",
]

YES_REASONS = [
    "The brief is clear and I see nothing against it.",
    "Fits the rules as far as I can tell.",
    "Looks fine to me.",
    "Good for Unicorn.",
    "",
    "",
]
NO_REASONS = [
    "The brief does not say who will do the work or when.",
    "I think this needs more information before we decide.",
    "This looks like the same person twice; I do not trust it.",
    "The numbers in the brief do not add up for me.",
    "This should go to the unit's council first, not to us.",
    "I do not think this is what members need right now.",
    "The description is too short to judge whether it is safe.",
]
DISPUTES = [
    "Nobody came, but the session is marked as performed.",
    "The session ended after half the time.",
    "It was not what the offer said.",
    "The provider came two hours late and left early.",
]
REVIEWS_GOOD = [
    "Great, thank you!",
    "Friendly and on time.",
    "Exactly as described.",
    "Very good work, I will book again.",
    "Patient and helpful.",
]
REVIEWS_BAD = [
    "Came late.",
    "Not what I expected.",
    "Okay, but too short.",
]
JOIN_MESSAGES = [
    "Hi, I would like to work with you.",
    "I have done this for years and have time on weekends.",
    "Can I join? I live close by.",
    "",
]


def sloppy(text, rng) -> str:
    """How a lazy person writes: no capitals, no full stop, sometimes a typo."""
    if not text:
        return text
    text = text.lower().rstrip(".!")
    return typo(text, rng) if rng.random() < 0.5 else text


def say(sentences, rng, lazy=False) -> str:
    text = rng.choice(sentences)
    return sloppy(text, rng) if lazy else text
