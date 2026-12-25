"""Work that waits for its hours: one list for "Enter my hours" and for the Work page of a unit (P15.T34).

Other apps register what they know (the market: jobs, sessions, batches, work for other units), so that this one never
imports them. A row only asks. Its answer goes to the action that has always taken these hours, so the rules of P15.T21
stay where they are: hours come from what people order.
"""

from dataclasses import dataclass, field
from datetime import datetime

from . import services


@dataclass
class ToEnter:
    key: str  # "job-12": its place on the page, where a row of "Waiting for you" leads
    title: str  # "Garden help for Mira"
    line: str  # "Tue 22 Dec, 14:00. Agreed: 2 h"
    url: str  # where the answer goes
    when: datetime
    send: dict = field(default_factory=dict)  # what goes with the answer, unseen
    question: str = ""  # "How long did it take?"; empty when the time is settled already
    hint: str = ""
    minutes: int | None = None  # the time agreed, as a first answer
    day: str = ""  # a batch can take several days: the day to begin with
    made: str = ""  # a batch: how many it should be, for "Are they finished?"
    button: str = ""
    others: list = field(default_factory=list)  # other answers: (words, url, what goes with it)
    later: bool = False  # not waiting now, but its hours can be entered: under "Show more"


SOURCES: list = []  # functions(member, units, mine) -> iterable of ToEnter


def register(source):
    if source not in SOURCES:
        SOURCES.append(source)


def for_member(member) -> list:
    """Everything of this member that waits for its hours, the oldest first."""
    return _rows(member, services.works_in(member, ending=True), True)


def for_unit(member, unit) -> list:
    """The same for one unit, with the work of the colleagues."""
    return _rows(member, [unit], False)


def _rows(member, units, mine) -> list:
    if not units:
        return []
    return sorted((row for source in SOURCES for row in source(member, units, mine)), key=lambda row: row.when)
