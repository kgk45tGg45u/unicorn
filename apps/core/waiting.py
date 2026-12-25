"""What waits for a member, and what is coming (P15.T31): one list on the home page, collected from every app.

An app registers functions in its `ready()`; each gets a member and gives `Waiting` or `Coming` rows. Only things that
this member can do something about belong here, with one short sentence and the page where it is done.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.utils import timezone

# What a row is about; the place "My work" shows only the rows about work.
WORK, BUY, DECIDE, ME = "work", "buy", "decide", "me"


@dataclass
class Waiting:
    title: str  # what it is: "Ben asks for 2 hours of garden help"
    url: str
    line: str = ""  # what to do: "Say yes, or propose another day."
    kind: str = WORK
    icon: str = "next"
    until: datetime | None = None  # the last moment, if there is one: these come first
    do: str = ""  # the word on the row's button: "Answer", "Enter hours", "Vote"


@dataclass
class Coming:
    when: datetime
    title: str
    url: str
    line: str = ""
    kind: str = WORK
    all_day: bool = False

    @property
    def date(self) -> date:
        return timezone.localtime(self.when).date()


SOURCES: list = []  # functions(member) -> iterable of Waiting
COMING: list = []  # functions(member, until) -> iterable of Coming


def register(source=None, coming=None):
    if source is not None and source not in SOURCES:
        SOURCES.append(source)
    if coming is not None and coming not in COMING:
        COMING.append(coming)


ORDER = (WORK, BUY, ME, DECIDE)  # people who wait for somebody come before votes that stay open for days
SOON = timedelta(days=2)


def for_member(member, kinds=None) -> list:
    """Everything that waits for this member: first what must be answered soon, then in the order of ORDER."""
    if member is None:
        return []
    rows = [row for source in SOURCES for row in source(member) if kinds is None or row.kind in kinds]
    soon = timezone.now() + SOON
    return sorted(rows, key=lambda row: (row.until is None or row.until > soon, ORDER.index(row.kind)))


def coming_for(member, days=7, kinds=None) -> list:
    """The agreed work and orders of the coming days, the soonest first."""
    if member is None:
        return []
    until = timezone.now() + timedelta(days=days)
    rows = [row for source in COMING for row in source(member, until) if kinds is None or row.kind in kinds]
    return sorted(rows, key=lambda row: row.when)


def start_of(day: date) -> datetime:
    """The beginning of a day, for things that have a day but no hour."""
    return timezone.make_aware(datetime(day.year, day.month, day.day))
