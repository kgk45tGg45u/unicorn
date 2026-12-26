from decimal import Decimal, InvalidOperation

import pytest
from django.core.exceptions import ValidationError

from apps.core.fields import DurationField
from apps.core.money import cur, minutes_to_uniq, typed, uniq


def test_uniq_rounds_to_four_places():
    assert uniq("1.23456") == Decimal("1.2346")


def test_cur_rounds_to_two_places():
    assert cur("1.005") == Decimal("1.00")  # half-even


def test_float_is_refused():
    with pytest.raises(TypeError):
        uniq(0.1)
    with pytest.raises(TypeError):
        cur(0.1)


def test_numbers_are_read_as_people_type_them():
    assert [typed(x) for x in ("2.5", " 2,5 ", 0, "0")] == [Decimal("2.5"), Decimal("2.5"), 0, 0]


@pytest.mark.parametrize("wrong", ["nan", "NaN", "infinity", "-inf", "a lot", "", None])
def test_only_real_numbers_are_amounts(wrong):
    """ "nan" and "infinity" are numbers for the computer. Typed into a form they must not end in an error page."""
    with pytest.raises(InvalidOperation):
        typed(wrong)
    if wrong:
        for amount in (uniq, cur):
            with pytest.raises(InvalidOperation):
                amount(wrong)
        field = DurationField(required=False)
        with pytest.raises(ValidationError):
            field.clean(field.widget.value_from_datadict({"time_h": wrong}, {}, "time"))


def test_minutes_to_uniq():
    assert minutes_to_uniq(90) == Decimal("1.5000")
