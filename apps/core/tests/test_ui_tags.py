"""One way to draw a question, and hours and days in plain words (P15.T31)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django import forms
from django.template import Context, Template
from django.utils import timezone

from apps.core.templatetags import ui_tags as ui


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
    assert ui.hm(minutes) == short.replace(" ", "\u00a0")  # never broken over two lines
    assert ui.long_hm(minutes) == long


@pytest.mark.parametrize(
    "amount, text", [("3.2500", "3.25"), ("2.0000", "2"), ("0.1425", "0.14"), ("0.0021", "0.0021"), ("0", "0")]
)
def test_amounts_without_needless_zeros(amount, text):
    assert ui.uniq(Decimal(amount)) == text


def test_days_as_people_say_them():
    today = timezone.localdate()
    assert (ui.day(today), ui.day(today + timedelta(days=1)), ui.day(today - timedelta(days=1))) == (
        "today", "tomorrow", "yesterday",
    )  # fmt: skip
    far = today.replace(year=today.year + 2, month=3, day=5)
    assert ui.day(far) == far.strftime("%a ") + "5 Mar " + str(far.year)
    assert ui.day(None) == ""


class Form(forms.Form):
    name = forms.CharField(label="How should others call you?", help_text="A first name is enough.")
    town = forms.CharField(required=False)
    how = forms.ChoiceField(
        widget=forms.RadioSelect, choices=[("ask", "They ask me\nI choose the day."), ("free", "They choose a time")]
    )
    ok = forms.BooleanField(label="I agree")


def draw(form, tag):
    return Template("{% load ui_tags %}" + tag).render(Context({"form": form}))


def test_a_question_has_its_label_hint_example_and_problem_in_reach_of_a_screen_reader():
    html = draw(Form({}), '{% ask form.name example="Anna" %}')
    assert '<label class="form-label" for="id_name">How should others call you?' in html
    assert "A first name is enough. For example: Anna" in html
    assert 'aria-describedby="hint-id_name problem-id_name"' in html
    assert 'id="hint-id_name"' in html and 'id="problem-id_name"' in html and "has-problem" in html
    assert 'class="form-control"' in html and html.index("hint-id_name") < html.index("<input")


def test_a_question_may_be_left_empty_and_may_depend_on_another_answer():
    html = draw(Form(), '{% ask form.town show_if="how=ask" %}')
    assert "(you can leave this empty)" in html and 'data-show-if="how=ask"' in html


def test_choices_are_cards_with_a_second_line():
    html = draw(Form({"how": "ask"}), "{% ask form.how %}")
    assert "<fieldset" in html and "<legend" in html and html.count('type="radio"') == 2
    assert "<b>They ask me</b><span>I choose the day.</span>" in html
    assert html.count(" checked") == 1 and 'value="ask" checked' in html


def test_a_tick_is_one_card_with_its_words():
    html = draw(Form(), "{% ask form.ok %}")
    assert 'type="checkbox"' in html and "<b>I agree</b>" in html and 'for="id_ok"' in html
