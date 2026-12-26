"""The forms for a new topic (P06.T03, P15.T35): each kind asks its own first question, with an example."""

from dataclasses import dataclass

from django import forms
from django.db.models import Case, IntegerField, Q, When
from django.utils.translation import gettext_lazy as _

from apps.core.fields import DurationField

TASKS = 8  # as many tasks can be written one by one; more of them as a list


@dataclass(frozen=True)
class Words:
    """How the form asks for one kind of topic: its first question with an example, and what else to say."""

    title: str
    example: str
    more: str = _("Do you want to say more?")
    more_hint: str = ""
    title_hint: str = _("In a few words.")
    send: str = _("Send it")


WORDS = {
    "question": Words(_("What do you want to know?"), _("Who can repair a sewing machine?"), send=_("Ask")),
    "idea": Words(
        _("What is your idea?"),
        _("a shelf with books that everybody can take home"),
        _("Tell us more about it"),
        _("What would be better then? What is needed for it?"),
    ),
    "complaint": Words(
        _("What is not right?"),
        _("three times nobody came at the time we agreed"),
        _("What happened?"),
        _("When was it, and what should be different?"),
    ),
    "close_unit": Words(
        _("Why should it be closed?"),
        _("we move to another town"),
        more_hint=_("The colleagues of this workplace decide. What is agreed with customers is still done."),
        send=_("Ask the colleagues"),
    ),
    "join_forces": Words(
        _("With which other workplace, and why?"),
        _("with the bakery in Mill Road, because we need only one oven then"),
        more_hint=_("The colleagues of your workplace decide."),
        send=_("Ask the colleagues"),
    ),
    "plan_proposal": Words(
        _("What do you suggest?"), _("a workshop for bicycles in every town"), _("Why would that be good?")
    ),
    "delegate": Words(
        _("What has to be done?"),
        _("sign the contract for the new storeroom"),
        _("Do you want to add a longer text?"),
    ),
    "task_list": Words(
        _("What is the list for?"), _("clean and paint the common room"), _("Do you want to add a longer text?")
    ),
    "poll": Words(
        _("What do you want to ask all members?"),
        _("Shall we have a summer party in June?"),
        _("What should they know before they answer?"),
        title_hint=_("Write a question to which people can say yes or no. All members vote on it."),
        send=_("Ask all members"),
    ),
    "referendum_request": Words(
        _("What shall all members vote on?"),
        _("Shall Unicorn have its own sewing school?"),
        _("Why is it important?"),
        title_hint=_(
            "Write a question to which people can say yes or no. The vote takes place when enough members sign."
        ),
    ),
}


class CheckQuestion(forms.Form):
    """The small question that shows that a decider has read the text. Unicorn writes one when these stay empty."""

    check_question = forms.CharField(label=_("Your question"), max_length=300, required=False)
    answer_0 = forms.CharField(label=_("First answer"), max_length=120, required=False)
    answer_1 = forms.CharField(label=_("Second answer"), max_length=120, required=False)
    answer_2 = forms.CharField(label=_("Third answer"), max_length=120, required=False)
    correct = forms.ChoiceField(
        label=_("Which answer is right?"),
        choices=[("0", _("the first one")), ("1", _("the second one")), ("2", _("the third one"))],
        required=False,
    )
    check_hint = forms.CharField(
        label=_("Where in your text is the answer?"),
        help_text=_("Whoever answers wrong reads this and tries once more. For example: the second sentence"),
        max_length=200,
        required=False,
    )

    def own_check(self) -> dict | None:
        """The author's own question, or None when all of it was left empty."""
        d = self.cleaned_data
        if not any((d.get(k) or "").strip() for k in ("check_question", "answer_0", "answer_1", "answer_2")):
            return None
        return {
            "question": d.get("check_question", ""),
            "choices": [d.get("answer_0", ""), d.get("answer_1", ""), d.get("answer_2", "")],
            "correct": int(d["correct"]) if d.get("correct") else None,
            "hint": d.get("check_hint", ""),
        }

    def own_check_fields(self):
        return [self[name] for name in CheckQuestion.base_fields if name in self.fields]

    @property
    def own_check_open(self) -> bool:
        """Shown opened when something was written there, or when it has a problem."""
        return any(f.errors or (f.name != "correct" and f.value()) for f in self.own_check_fields())


class TicketForm(CheckQuestion):
    title = forms.CharField(max_length=160, error_messages={"required": _("Please write in a few words what it is.")})
    unit = forms.ModelChoiceField(
        label=_("Which workplace?"),
        queryset=None,
        empty_label=_("Please choose"),
        error_messages={"required": _("Please choose the workplace.")},
    )
    brief = forms.CharField(
        label=_("What should people know about it?"),
        help_text=_("Members chosen at random read this and then say yes or no. Write why it is needed."),
        widget=forms.Textarea(attrs={"rows": 5}),
        required=False,
    )
    body = forms.CharField(widget=forms.Textarea(attrs={"rows": 5}), required=False)

    def __init__(self, *args, info, member=None, **kwargs):
        from apps.units.models import Unit

        super().__init__(*args, **kwargs)
        self.info, words = info, WORDS.get(info.key, Words(_("What is it about?"), ""))
        self.words = words
        self.fields["title"].label, self.fields["title"].help_text = words.title, words.title_hint
        self.fields["body"].label, self.fields["body"].help_text = words.more, words.more_hint
        if info.unit_scope:  # one's own workplaces come first
            mine = (
                Q(pk__in=member.unit_memberships.filter(left_at__isnull=True).values("unit_id")) if member else Q(pk=0)
            )
            self.fields["unit"].queryset = (
                Unit.objects.exclude(status__in=["closed", "merged"])
                .exclude(kind="coordination")
                .annotate(others=Case(When(mine, then=0), default=1, output_field=IntegerField()))
                .order_by("others", "name")
            )
        else:
            del self.fields["unit"]
        if not info.needs_brief:
            for name in ("brief", *CheckQuestion.base_fields):
                del self.fields[name]
        if info.key == "task_list":
            for n in range(1, TASKS + 1):
                self.fields[f"task{n}"] = forms.CharField(
                    label=_("What has to be done?"), max_length=120, required=False
                )
                self.fields[f"time{n}"] = DurationField(label=_("How long does it take?"), step=15, required=False)
                self.fields[f"more{n}"] = forms.CharField(
                    label=_("What should people know who do it?"), max_length=300, required=False
                )
            self.fields["tasks"] = forms.CharField(
                label=_("Many tasks, one in each line"),
                help_text=_("The task, then | and the minutes, then | and what else people should know."),
                widget=forms.Textarea(attrs={"rows": 6}),
                required=False,
            )
        if info.key == "delegate":
            self.fields["spend_limit_eur"] = forms.DecimalField(
                label=_("How many of the shared euros may this person spend at most?"),
                help_text=_("Leave it empty if nothing has to be paid."),
                min_value=0,
                max_digits=14,
                decimal_places=2,
                required=False,
                widget=forms.TextInput(attrs={"inputmode": "decimal"}),
                error_messages={"invalid": _("Please write the amount as a number, for example 120.")},
            )
            self.fields["may_sign"] = forms.BooleanField(
                label=_("This person may sign contracts for all of us"), required=False
            )
            self.fields["may_represent"] = forms.BooleanField(
                label=_("This person may speak for all of us"), required=False
            )

    @property
    def task_rows(self) -> list[dict]:
        """The fields of each task. `open`: this one or a later one was filled in, so the page shows it."""
        rows, later = [], False
        for n in range(TASKS, 0, -1):
            title, time, more = self[f"task{n}"], self[f"time{n}"], self[f"more{n}"]
            later = later or bool(title.value() or time.value() or more.value() or title.errors or time.errors)
            rows.insert(0, {"n": n, "title": title, "time": time, "more": more, "open": later})
        return rows

    def clean_tasks(self):
        rows = []
        for line in self.cleaned_data["tasks"].splitlines():
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 2 or not parts[0] or not parts[1].isdigit() or int(parts[1]) < 1:
                raise forms.ValidationError(_("Please write each line like this: Clean the room | 60"))
            rows.append(
                {"title": parts[0], "minutes": int(parts[1]), "description": parts[2] if len(parts) > 2 else ""}
            )
        return rows

    def clean(self):
        d = super().clean()
        if self.info.key == "task_list":
            rows = []
            for n in range(1, TASKS + 1):
                title, minutes = (d.get(f"task{n}") or "").strip(), d.get(f"time{n}")
                if title and not minutes and f"time{n}" not in self.errors:
                    self.add_error(f"time{n}", _("Please say how long, in hours and minutes."))
                elif minutes and not title:
                    self.add_error(f"task{n}", _("Please write what has to be done."))
                elif title:
                    rows.append({"title": title, "minutes": minutes, "description": (d.get(f"more{n}") or "").strip()})
            d["tasks"] = rows + (d.get("tasks") or [])
            if not d["tasks"] and not self.errors:
                self.add_error("task1", _("Please write at least one task."))
        if self.info.needs_brief and not (d.get("brief") or "").strip():
            if (d.get("body") or "").strip():
                d["brief"] = d["body"]
            elif "brief" not in self.errors:
                self.add_error("brief", _("Please write what it is about and why, for the people who decide."))
        return d

    def extra_payload(self):
        d = self.cleaned_data
        if self.info.key == "task_list":
            return {"tasks": d["tasks"]}
        if self.info.key == "delegate":
            return {"needs_delegate": True, "powers": self._powers()}
        return {}

    def _powers(self):
        d = self.cleaned_data
        return {
            "spend_limit_eur": float(d.get("spend_limit_eur") or 0),
            "may_sign": bool(d.get("may_sign")),
            "may_represent": bool(d.get("may_represent")),
        }

    def brief_and_check(self):
        """What the deciders read, and the small question about it: the author's own, or one from Unicorn."""
        from . import briefs

        d = self.cleaned_data
        if not self.info.needs_brief:
            return "", None
        if self.info.key == "task_list":
            brief, check = briefs.with_tasks(d["brief"], d["tasks"])
        else:
            brief, check = briefs.with_powers(d["brief"], d["title"], self._powers())
        return brief, self.own_check() or check


class DisagreementForm(forms.Form):
    """Ask for help with a disagreement (P15.T28). The app writes the brief from these two answers."""

    other = forms.CharField(
        label=_("Who is the other side?"),
        help_text=_("Their member number, for example M-7KQ2-9XNF, or the name of the workplace."),
        max_length=80,
        error_messages={"required": _("Please write who the other side is.")},
    )
    happened = forms.CharField(
        label=_("What happened?"),
        help_text=_(
            "Say it in your own words. For example: we agreed on two hours on Saturday, nobody came, and I got no "
            "answer to my message."
        ),
        widget=forms.Textarea(attrs={"rows": 5, "maxlength": 2000}),
        max_length=2000,
        error_messages={"required": _("Please say in a few words what happened.")},
    )
    wish = forms.CharField(
        label=_("What would be a good solution for you?"),
        help_text=_("For example: we find a new day, or I get my UNIQ back."),
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 1000}),
        max_length=1000,
        required=False,
    )


class HardFrameForm(CheckQuestion):
    rule = forms.CharField(
        label=_("Which rule should change?"),
        help_text=_("Its number stands on the page “The rules”. For example: HF-2"),
        max_length=120,
        error_messages={"required": _("Please write which rule should change.")},
    )
    new_text = forms.CharField(
        label=_("How should it read?"),
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": _("Please write the new text.")},
    )
    why = forms.CharField(
        label=_("Why is it needed?"),
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": _("Please write why it is needed.")},
    )
    code_change = forms.CharField(
        label=_("What changes in the program?"),
        help_text=_("Ask somebody who knows the program."),
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": _("Please write what changes in the program.")},
    )
    authors = forms.CharField(
        label=_("Who worked on it?"),
        help_text=_(
            "One person in each line: the name, then | and one sentence about what they know. For example: "
            "Ada | she has worked with tax law for ten years"
        ),
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": _("Please write who worked on it.")},
    )
    forecast = forms.FileField(
        label=_("What would happen then?"),
        help_text=_("Add a file with the forecast. PDF, JPEG or PNG."),
        error_messages={"required": _("Please add the forecast as a file.")},
    )
    brief = forms.CharField(
        label=_("Is there anything else people should know?"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean_authors(self):
        rows = []
        for line in self.cleaned_data["authors"].splitlines():
            if line.strip():
                name, _sep, expertise = line.partition("|")
                rows.append({"name": name.strip(), "expertise": expertise.strip()})
        return rows

    def main_fields(self):
        return [self[name] for name in HardFrameForm.base_fields if name not in CheckQuestion.base_fields]
