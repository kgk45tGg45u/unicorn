"""The pages use everyday words, not the book's words (owner, 2026-12-25; docs/10, "The words on the pages").

Every text that people can see is marked for translation, so this test can read them all: in the templates, and in the
Python code. The pages of the operators, the test world and the read-only admin keep the book's words.
"""

import ast
import re
from pathlib import Path

from django.conf import settings

ROOT = Path(settings.BASE_DIR)
KEEP_THE_BOOKS_WORDS = ("apps/operators/", "apps/testworld/", "/tests/", "/migrations/", "/management/", "/admin.py")
FOR_OPERATORS = ("apps/core/health.py",)  # letters to the people who run the server

# the book's word -> what the pages say instead (docs/10)
WORDS = {
    r"units?": "workplace",
    r"recipes?": "what it needs",
    r"inputs?|input-output": "needed thing; how everything is made",
    r"councils?": "colleagues; local group; group of customers",
    r"responsible": "contact person",
    r"tickets?": "topic, question, idea",
    r"trade fund|the fund": "the shared euros",
    r"holders?": "euro keeper",
    r"needs board": "what people are looking for",
    r"confirmers?|panels?": "members chosen at random",
    r"batch(es)?": "one go",
    r"on hold|escrow|set-aside": "set aside; the part for everyone",
    r"periods?": "month",
    r"flags?|flagged": "report",
    r"referendums?|referenda|ballots?": "vote of all members",
    r"mediations?|mediators?": "help with a disagreement",
    r"seats?|slots?|sessions?": "you were chosen; date",
    r"briefs?": "in short",
    r"mandates?|delegates?": "the person chosen to do it",
    r"trust (rating|score)s?|cap": "how much you may keep, and why; points",
    r"(payment|purchase) requests?": "please pay; something to buy",
    r"plan check|hard frame|defaults?|parameters?": "check against the plan; basic rules; rules members can change",
    r"vouch(ed|er|es|ing)?|identity helpers?|in-person check": "confirm that you know someone; member who checks IDs",
    r"applicants?|verified|re-?authenticat\w*": "new, not confirmed yet; member; is it really you?",
    r"flat tax|lead time|placeholders?|euro content": "tax; how long it takes; nobody makes it yet; euros in it",
    r"dormant|quorum|turnout|abstain\w*|eligible": "quiet; how many have to answer; I do not mind",
    r"courier|carriers?|outside customers?": "a member brings it; parcel service; people outside Unicorn",
    r"standing orders?|loss reserve|tax reserve|trade codes?": "comes again and again; kept for losses; kind of work",
    r"(benefit|guarantee) claims?|recovery codes?|passkeys?": "help with my bills; emergency code; face or finger",
    r"coordination|default world|warning lights?|planning groups?": "deciding together; on the computer; signs",
    r"capitalist|escrow|ledger|payload|retirement": "job outside Unicorn; books; saved for later",
}
FORBIDDEN = re.compile(r"\b(" + "|".join(WORDS) + r")\b", re.I)

# Sentences in which such a word is an everyday word, or explains itself.
FINE = (
    "like theatre tickets",
    "also called a passkey",
    # names of accounts that only the read-only admin shows
    *("Fund 1", "Fund 2", "retirement"),
)


def _in_template(path):
    text = path.read_text()
    for m in re.finditer(r"{%\s*translate\s+(?:\"([^\"]*)\"|'([^']*)')", text):
        yield text[: m.start()].count("\n") + 1, m[1] or m[2]
    for m in re.finditer(r"{%\s*blocktranslate[^%]*%}(.*?){%\s*endblocktranslate\s*%}", text, re.S):
        yield text[: m.start()].count("\n") + 1, m[1]


def _in_python(path):
    source = path.read_text()
    if "gettext" not in source:
        return
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("_", "gettext", "gettext_lazy", "ngettext"):
                for a in node.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        yield node.lineno, a.value


def _texts():
    for folder in ("apps", "templates"):
        for path in sorted((ROOT / folder).rglob("*")):
            name = "/" + str(path.relative_to(ROOT))
            if path.suffix not in (".html", ".txt", ".py") or any(
                k in name for k in KEEP_THE_BOOKS_WORDS + FOR_OPERATORS
            ):
                continue
            for line, text in _in_python(path) if path.suffix == ".py" else _in_template(path):
                yield f"{name[1:]}:{line}", text


def test_the_pages_do_not_use_the_words_of_the_book():
    texts = list(_texts())
    assert len(texts) > 3000  # it really reads them
    found = []
    for where, text in texts:
        said = re.sub(r"{{.*?}}|{%.*?%}|%\(\w+\)[sd]", " ", text)
        if FORBIDDEN.search(said) and not any(phrase in text for phrase in FINE):
            found.append(f"{where}: {' '.join(text.split())[:120]}")
    assert found == [], "Please use everyday words here, see docs/10:\n" + "\n".join(found)
