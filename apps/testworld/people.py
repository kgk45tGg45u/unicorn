"""Who the fake people are: names, birth dates, places, and the ways lazy people get them wrong.

Everything comes from the world's seed and the person's number, so a person's identity never has to be stored
anywhere except where everyone's is (MemberPrivate, encrypted). A second sign-up of the same person (a twin) is
made from the first person's number, so the duplicate check can find it.
"""

import random
from dataclasses import dataclass
from datetime import date

FIRST_NAMES = (
    "Anna Lena Marie Sophie Emma Hannah Lea Laura Julia Sarah Katharina Johanna Clara Paula Mia Lina Frieda Ida "
    "Greta Charlotte Nele Merle Pia Jana Nina Sabine Petra Monika Andrea Claudia Birgit Ulrike Heike Karin Ingrid "
    "Fatma Ayse Elif Zeynep Leyla Amira Yasmin Mariam Olga Natalia Irina Agnieszka Katarzyna Ewa Joanna Marta "
    "Giulia Chiara Lucia Ines Carmen Ana Sofia Maya Noor Hiba Amina Thanh Linh Mai Aiko Priya Ada "
    "Lukas Leon Paul Jonas Felix Max Elias Noah Ben Finn Luca Moritz Jan Tim Tobias Florian Sebastian Michael "
    "Thomas Andreas Stefan Markus Frank Jürgen Uwe Klaus Peter Wolfgang Dieter Mehmet Ahmet Mustafa Emre Can "
    "Hasan Ali Omar Karim Yusuf Samir Bilal Dmitri Sergej Pavel Andrzej Piotr Tomasz Marek Giovanni Marco Luca "
    "Diego Pablo Carlos Joao Kofi Kwame Daniel David Samuel Arjun Ravi Hiro Minh Duc Nikolai Bruno Emil Oskar"
).split()

LAST_NAMES = (
    "Müller Schmidt Schneider Fischer Weber Meyer Wagner Becker Schulz Hoffmann Schäfer Koch Bauer Richter Klein "
    "Wolf Schröder Neumann Schwarz Zimmermann Braun Krüger Hofmann Hartmann Lange Schmitt Werner Krause Meier "
    "Lehmann Köhler Herrmann König Walter Mayer Huber Kaiser Fuchs Peters Lang Scholz Möller Weiß Jung Hahn "
    "Schubert Vogel Friedrich Keller Günther Frank Berger Winkler Roth Beck Lorenz Baumann Franke Albrecht "
    "Yılmaz Kaya Demir Şahin Çelik Yıldız Öztürk Aydın Arslan Doğan Kowalski Nowak Wiśniewski Wójcik Kamińska "
    "Ivanova Petrov Smirnov Kuznetsova Popescu Rossi Russo Ferrari Esposito Bianchi García Fernández López "
    "Martínez Silva Santos Nguyen Tran Pham Le Hoang Mensah Owusu Haddad Khalil Nasser Rahimi Hosseini Sharma "
    "Patel Tanaka Suzuki Kim Park Novak Horváth Jansen De Vries Andersen Larsen Nielsen O'Brien"
).split()

# Places: (country, currency, town, postcodes). Most people live in Berlin, some elsewhere in Germany, a few abroad.
BERLIN = (
    "10115 10117 10119 10178 10243 10245 10247 10249 10405 10407 10435 10437 10439 10551 10553 10555 10585 10623 "
    "10627 10707 10711 10715 10777 10781 10785 10823 10827 10961 10965 10967 10997 10999 12043 12045 12047 12049 "
    "12051 12053 12055 12059 12099 12103 12105 12157 12161 12163 12167 12203 12207 12247 12277 12305 12347 12351 "
    "12355 12435 12437 12439 12459 12487 12524 12555 12557 12587 12619 12627 12679 12683 12687 13051 13055 13059 "
    "13086 13088 13125 13156 13187 13189 13347 13349 13351 13353 13357 13403 13407 13435 13465 13503 13581 13583 "
    "13587 13591 13597 13627 14050 14053 14057 14059 14089 14109 14129 14163 14167 14193 14197 14199"
).split()
ELSEWHERE_DE = [
    ("Hamburg", ["20095", "20249", "20357", "22765", "22767"]),
    ("München", ["80331", "80469", "81541", "81667"]),
    ("Leipzig", ["04109", "04275", "04315"]),
    ("Köln", ["50667", "50733", "50823"]),
    ("Potsdam", ["14467", "14469", "14482"]),
    ("Frankfurt am Main", ["60311", "60316", "60389"]),
    ("Dresden", ["01067", "01099", "01277"]),
]
ABROAD = [
    ("AT", "EUR", "Wien", ["1010", "1070", "1150"]),
    ("NL", "EUR", "Amsterdam", ["1012 AB", "1053 CK"]),
    ("PL", "PLN", "Szczecin", ["70-001", "71-415"]),
    ("CH", "CHF", "Zürich", ["8001", "8004"]),
]


@dataclass(frozen=True)
class Identity:
    first: str
    last: str
    birth_date: date
    country: str
    currency: str
    town: str
    postcode: str
    phone: str

    @property
    def legal_name(self):
        return f"{self.first} {self.last}"


def _rng(seed, *parts):
    return random.Random(":".join(str(p) for p in (seed, *parts)))


def identity(seed, number) -> Identity:
    """The person behind fake person `number`. Everyone is an adult (docs/12 question 15 is still open)."""
    rng = _rng(seed, "identity", number)
    first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
    born = date(rng.randint(1948, 2006), rng.randint(1, 12), rng.randint(1, 28))
    roll = rng.random()
    if roll < 0.78:
        country, currency, town, postcode = "DE", "EUR", "Berlin", rng.choice(BERLIN)
    elif roll < 0.95:
        town, codes = rng.choice(ELSEWHERE_DE)
        country, currency, postcode = "DE", "EUR", rng.choice(codes)
    else:
        country, currency, town, codes = rng.choice(ABROAD)
        postcode = rng.choice(codes)
    prefix = {"DE": "+49 1", "AT": "+43 6", "NL": "+31 6", "PL": "+48 5", "CH": "+41 7"}[country]
    phone = f"{prefix}{rng.randint(50, 79)} {rng.randint(1000000, 9999999)}"
    return Identity(first, last, born, country, currency, town, postcode, phone)


def habits(seed, number) -> random.Random:
    """A person's own random source for how they type things: the same every time they sign up."""
    return _rng(seed, "habits", number)


def _ascii(text):
    table = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "ı": "i", "ş": "s", "ç": "c", "ğ": "g",
                           "ś": "s", "ń": "n", "ł": "l", "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u",
                           "ã": "a", "ñ": "n", "ø": "o", "'": "", " ": ""})  # fmt: skip
    return text.lower().translate(table)


def email_for(seed, number, twin=False) -> str:
    """At the reserved `.invalid` domain (RFC 6761): no mail can ever reach it, and the app drops it anyway."""
    who = identity(seed, number)
    tail = "2" if twin else ""
    return f"{_ascii(who.first)}.{_ascii(who.last)}{tail}.{number}@test-person.invalid"


def typo(text, rng) -> str:
    """One small slip of the fingers: two letters swapped, one doubled, or one missing."""
    if len(text) < 4:
        return text
    i = rng.randrange(1, len(text) - 2)
    kind = rng.random()
    if kind < 0.4:
        return text[:i] + text[i + 1] + text[i] + text[i + 2 :]
    if kind < 0.7:
        return text[: i + 1] + text[i] + text[i + 1 :]
    return text[:i] + text[i + 1 :]


def display_name(who: Identity, lazy, rng) -> str:
    if not lazy:
        return rng.choice([who.first, f"{who.first} {who.last[0]}.", who.legal_name, f"{who.first} {who.last}"])
    return rng.choice(
        [
            who.first.lower(),
            f"{_ascii(who.first)}{who.last[0].lower()}",
            f"{who.first[0]}.",
            f"{_ascii(who.first)}{who.birth_date.year}",
            typo(who.first, rng),
            f"  {who.first}  ",
            who.legal_name.lower(),
        ]
    )


def lazy_postcode(who: Identity, rng) -> str:
    """What a lazy person types for the postcode: nothing, a slip, or the town as well."""
    return rng.choice(
        [
            "",
            "",
            typo(who.postcode, rng),
            who.postcode[:-1],
            who.postcode.replace("0", "O"),
            f"{who.postcode} {who.town}"[:12],
            who.postcode,
        ]
    )
