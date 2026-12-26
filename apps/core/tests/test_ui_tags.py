"""One way to draw a question (P15.T31)."""

from django import forms
from django.template import Context, Template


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
