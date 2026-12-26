"""Numbers, days and lengths of time as people say them (P15.T31, P15.T35)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.template import Context, Template
from django.utils import timezone
from freezegun import freeze_time

from apps.core import words


@pytest.mark.parametrize(
    "minutes, short, long",
    [
        (150, "2 h 30 min", "2 hours 30 minutes"),
        (60, "1 h", "1 hour"),
        (45, "45 min", "45 minutes"),
        (0, "0 min", "0 hours"),
    ],
)
def test_hours_in_plain_words(minutes, short, long):
    assert words.hm(minutes) == short.replace(" ", "\u00a0")  # never broken over two lines
    assert words.long_hm(minutes) == long


@pytest.mark.parametrize(
    "amount, text",
    [
        ("3.2500", "3.25"),
        ("2.0000", "2"),
        ("0.1425", "0.14"),
        ("0.2850", "0.29"),
        ("10.0000", "10"),
        ("0.0021", "0.0021"),
        ("0", "0"),
    ],
)
def test_amounts_without_needless_zeros(amount, text):
    assert words.uniq(Decimal(amount)) == text


def test_days_as_people_say_them():
    today = timezone.localdate()
    assert (words.day(today), words.day(today + timedelta(days=1)), words.day(today - timedelta(days=1))) == (
        "today", "tomorrow", "yesterday",
    )  # fmt: skip
    far = today.replace(year=today.year + 2, month=3, day=5)
    assert words.day(far) == far.strftime("%a ") + "5 Mar " + str(far.year)
    assert words.day(None) == ""


@freeze_time("2026-12-25 12:00")
def test_a_message_names_the_day_itself_because_it_is_read_later():
    """ "Tomorrow" would be wrong as soon as somebody reads the message the day after."""
    evening = datetime(2026, 12, 26, 23, 30, tzinfo=UTC)  # already the 27th in Berlin
    assert words.on_day(evening) == "Sun 27 Dec" and words.at_time(evening) == "Sun 27 Dec, 00:30"
    assert words.day(evening - timedelta(hours=2)) == "tomorrow" and words.on_day(evening - timedelta(hours=2)) == (
        "Sat 26 Dec"
    )
    assert words.on_day(evening.date().replace(year=2027, month=1)) == "Tue 26 Jan 2027"
    assert words.month(evening) == "December 2026" and words.at_time(None) == words.on_day(None) == ""


def test_a_number_never_looks_like_a_computer_wrote_it():
    assert [words.plain(n) for n in (Decimal("10.0000"), Decimal("2.50"), 0, None, Decimal("1000"))] == [
        "10", "2.5", "0", "0", "1000",
    ]  # fmt: skip


def test_the_pages_say_it_with_the_same_words():
    page = Template("{% load ui_tags %}{{ m|hm }}, {{ n|uniq }}, {{ d|day }}")
    assert page.render(Context({"m": 150, "n": Decimal("0.2850"), "d": timezone.localdate()})) == (
        f"{words.hm(150)}, 0.29, today"
    )
