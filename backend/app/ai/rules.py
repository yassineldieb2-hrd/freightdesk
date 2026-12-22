"""Deterministic Polish/English/German message understanding.

Used (1) as the offline fallback extractor when no LLM is reachable and (2) as the grounding
check for LLM output: a delay duration is only accepted if the driver's text actually contains one.
"""
from __future__ import annotations

import re
import unicodedata

from ..engine.geo import CITY_ALIASES, resolve_city

NUM_WORDS = {
    # en
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "ten": 10, "twelve": 12, "couple": 2, "few": None,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "dwadzieścia": 20, "trzydzieści": 30,
    # pl (incl. inflections)
    "jedna": 1, "jedną": 1, "jeden": 1, "jednej": 1, "dwie": 2, "dwa": 2, "dwóch": 2, "dwoch": 2,
    "trzy": 3, "trzech": 3, "cztery": 4, "czterech": 4, "pięć": 5, "pieć": 5, "pięciu": 5,
    "sześć": 6, "sześciu": 6, "siedem": 7, "osiem": 8, "dziesięć": 10, "kilka": None, "kilku": None,
    "półtorej": 1.5, "półtora": 1.5,
    # de
    "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6,
}

HOUR_UNITS = r"(?:h|hr|hrs|hour|hours|godz\.?|godzina|godziny|godzin|godzinę|godzine|stunde|stunden|std\.?)"
MIN_UNITS = r"(?:min|mins|minute|minutes|minut|minuty|minutę|minuten)"
NUM = r"(\d+(?:[.,]\d+)?|" + "|".join(sorted((re.escape(k) for k in NUM_WORDS), key=len, reverse=True)) + r")"

RE_HOURS = re.compile(rf"(?<![\w]){NUM}\s*-?\s*{HOUR_UNITS}(?![\w])", re.IGNORECASE)
RE_MINS = re.compile(rf"(?<![\w]){NUM}\s*-?\s*{MIN_UNITS}(?![\w])", re.IGNORECASE)
RE_HALF_HOUR = re.compile(r"\b(half an hour|pół godziny|pol godziny|halbe stunde)\b", re.IGNORECASE)
RE_HOUR_AND_HALF = re.compile(r"\b(an hour and a half|one and a half hours?|półtorej godziny|anderthalb stunden)\b",
                              re.IGNORECASE)
RE_AN_HOUR = re.compile(r"\b(an hour|godzinę|godzine|eine stunde)\b", re.IGNORECASE)

UNKNOWN_PHRASES = [
    "nobody knows", "no one knows", "noone knows", "no idea", "don't know", "dont know", "do not know",
    "not sure when", "unknown", "can't say", "cannot say", "no information", "no estimate", "no eta",
    "nie wiadomo", "nikt nie wie", "nie wiem", "brak informacji", "nie wiedzą", "nie wiedza", "nie mówią",
    "niewiadomo", "keine ahnung", "weiß nicht", "unbekannt", "niemand weiß",
]
APPROX_WORDS = ["około", "okolo", "ok.", "about", "around", "roughly", "approximately", "approx", "maybe",
                "probably", "estimate", "estimates", "szacuje", "szacuję", "chyba", "może", "pewnie",
                "mniej więcej", "etwa", "ungefähr", "circa", "ca.", "jeszcze", "another"]
CONFIRMED_WORDS = ["confirmed", "exactly", "potwierdzone", "potwierdził", "dokładnie", "bestätigt", "genau"]

TYPE_KEYWORDS: list[tuple[str, list[str]]] = [
    ("accident", ["accident", "crash", "collision", "wypadek", "kolizja", "kolizję", "unfall"]),
    ("breakdown", ["broken down", "broke down", "breakdown", "break down", "engine", "flat tyre", "flat tire",
                   "mechanic", "awaria", "awarii", "zepsuł", "zepsula", "zepsuła", "zepsuty", "mechanik",
                   "kapeć", "panne", "motorschaden", "defekt"]),
    ("unloading_delay", ["unload", "unloading", "rozładun", "rozladun", "rozładowanie", "entladung", "entladen"]),
    ("loading_delay", ["loading", "załadun", "zaladun", "załadowanie", "beladung", "beladen"]),
    ("border_delay", ["border", "customs", "granica", "granicy", "odprawa", "grenze", "zoll"]),
    ("traffic", ["traffic", "jam", "roadworks", "road works", "korek", "korku", "zator", "objazd", "stau"]),
]
WAREHOUSE_WORDS = ["warehouse", "magazyn", "magazynie", "dock", "rampa", "rampie", "lager", "depot"]

PL_MARKERS = ["ą", "ę", "ś", "ć", "ż", "ź", "ń", "ł", " nie ", "czekam", "jest", "jeszcze", "magazyn", "cześć",
              "godzin", "dzień dobry", "rozładun"]
DE_MARKERS = ["ich ", " ist ", "warte", "stunden", "lager", "panne", "noch ", "nicht", "hallo"]
LOC_PREPS = r"(?:near|close to|outside|in|at|by|koło|kolo|pod|obok|niedaleko|w|we|przy|bei|nahe|in der nähe von)"


def _norm(t: str) -> str:
    return unicodedata.normalize("NFC", t).lower()


def _num(token: str) -> float | None:
    token = token.lower().replace(",", ".")
    try:
        return float(token)
    except ValueError:
        return NUM_WORDS.get(token)


def detect_language(text: str) -> str:
    # place names (Łódź, Kraków…) say nothing about the writer's language
    words = (w.strip(".") for w in re.findall(r"[\wąćęłńóśźżäöüß.]+", _norm(text)))
    t = " " + " ".join(w for w in words if w and w not in CITY_ALIASES) + " "
    pl = sum(1 for m in PL_MARKERS if m in t)
    de = sum(1 for m in DE_MARKERS if m in t)
    if pl >= 1 and pl >= de:
        return "pl"
    if de >= 2:
        return "de"
    return "en"


# Spent time ("waiting 3 hours already", "2 hours ago") is not the delay that is still to come.
ELAPSED_BEFORE = re.compile(r"\b(już|juz|already|schon)\s*$")
# "now" counts only where it closes the clause: "three hours now." is time already spent.
ELAPSED_AFTER = re.compile(r"\s*(?:(?:already|ago|temu|już|juz|back|so far)\b|now(?=\s*(?:[.!,;?]|$)))")
# "I've waited 2 hours", "spent 3 hours at the dock": a past-tense verb right before the number.
ELAPSED_VERB = re.compile(
    r"\b(?:waited|spent|queued|stood|sat|czekałem|czekalem|czekałam|czekalam|czekaliśmy|czekalismy)"
    r"(?: here| there)?(?: for)?(?: about| around| over| almost| nearly)?\s*$")
RE_OR_TWO = re.compile(rf"(?<![\w]){NUM}\s*(?:{HOUR_UNITS}|{MIN_UNITS})\s+or\s+(?:two|three|so more|2|3)\b")
# "up to 3 hours" is a ceiling, not an estimate.
RE_UP_TO = re.compile(rf"\bup to\s+{NUM}\s*-?\s*(?:{HOUR_UNITS}|{MIN_UNITS})(?![\w])")
# "have been standing here for 5 hours" is spent time; "I will be waiting for 2 hours" is not.
ELAPSED_WAIT = re.compile(r"\b(?:been|standing|waiting|sitting)\b[^.!?,;]*?\bfor(?: about| around| over| almost| nearly)?\s*$")
FUTURE = re.compile(r"\b(?:will|shall|going to|gonna)\b|'ll\b")
RE_SINCE_PL = re.compile(r"\bod(?: około| ok\.)?\s*$")
RE_AND_A_HALF = re.compile(rf"(?<![\w]){NUM}\s+(?:and a half|i pół)\s+(?={HOUR_UNITS}(?![\w]))")
RE_RANGE = re.compile(
    rf"(?<![\w]){NUM}(?:\s*(?:{HOUR_UNITS}|{MIN_UNITS}))?(?:\s*[-–]\s*|\s+(?:to|or|do|lub|albo|bis|oder)\s+)"
    rf"{NUM}\s*-?\s*(?:{HOUR_UNITS}|{MIN_UNITS})(?![\w])"
    rf"|\bbetween\s+{NUM}\s+and\s+{NUM}\s*(?:{HOUR_UNITS}|{MIN_UNITS})(?![\w])")
RE_H_MM = re.compile(r"(?<![\w])(\d{1,2})\s*h\s*([0-5]\d)(?![\w])")


def _expand(t: str) -> str:
    """Rewrite compound durations ("dwie i pół godziny", "1h30") into a form the patterns read."""
    def half(m):
        v = _num(m.group(1))
        return f"{v + 0.5} " if v is not None else m.group(0)
    t = RE_AND_A_HALF.sub(half, t)
    t = RE_H_MM.sub(lambda m: f"{int(m.group(1)) * 60 + int(m.group(2))} minutes", t)
    t = t.replace("three quarters of an hour", "45 minutes")
    return re.sub(r"\bkwadrans\b", "15 minut", t)


# Listing every way to describe time already spent never ends, so a number also needs a sign that it
# looks forward. Without one, a person is asked: a needless question is cheaper than a wrong delay.
FORWARD_CUE = re.compile(
    r"(?:\b(?:will|would|should|could|might|may|shall|gonna|going to|expect\w*|estimat\w*|says|said|eta|delay\w*|late|"
    r"about|around|approx\w*|roughly|maybe|probably|another|more|takes?|needs?|left|remaining|at least|until|"
    r"za|potrwa\w*|będzie|bedzie|będę|bede|opóźni\w*|opozni\w*|spóźni\w*|spozni\w*|około|okolo|ok|jeszcze|"
    r"zajmie|może|moze|chyba|szacuj\w*|noch|etwa|ca|ungefähr|verspät\w*|dauert|wird)\b|'ll\b|\bto go\b)")


def _looks_forward(t: str) -> bool:
    if FORWARD_CUE.search(t):
        return True
    if re.search(rf"\bin\s+{NUM}\s*-?\s*(?:{HOUR_UNITS}|{MIN_UNITS})(?![\w])", t):
        return True
    # A bare reply to "how long?" ("2 hours", "45 min pls") is the estimate itself.
    rest = RE_MINS.sub(" ", RE_HOURS.sub(" ", t))
    return len(re.findall(r"[^\W\d_]+", rest)) <= 1


def find_duration_minutes(text: str) -> int | None:
    """Return the REMAINING delay stated in the text, or None when a person has to be asked."""
    t = _expand(_norm(text))
    if RE_RANGE.search(t) or RE_UP_TO.search(t) or RE_OR_TWO.search(t):
        return None   # "2-3 hours", "up to 3 hours": ask which number to plan around
    if RE_HOUR_AND_HALF.search(t):
        return 90
    total = 0.0
    found = hedged = False
    for pattern, factor in ((RE_HOURS, 60), (RE_MINS, 1)):
        for m in pattern.finditer(t):
            v = _num(m.group(1))
            before = t[max(0, m.start() - 20):m.start()]
            if v is None or _spent(t, m.start(), m.end()):
                continue
            total += v * factor
            found = True
            hedged = hedged or any(w in before for w in APPROX_WORDS)
    if not found and RE_HALF_HOUR.search(t):
        total, found = 30, True
    if not found and RE_AN_HOUR.search(t):
        total, found = 60, True
    # "No idea ... call you in 10 minutes": if the driver says it is unknown, accept a number only
    # when it is offered as an estimate ("maybe 2 hours").
    if not found or not _looks_forward(t) or (states_unknown(text) and not hedged):
        return None
    return int(round(total))


def _spent(t: str, start: int, end: int) -> bool:
    """True when the number at t[start:end] is time that has already passed."""
    before = t[max(0, start - 60):start]
    sentence = re.split(r"[.!?;]", before)[-1]
    if ELAPSED_BEFORE.search(before) or ELAPSED_AFTER.match(t, end) or RE_SINCE_PL.search(before):
        return True
    past = ELAPSED_WAIT.search(sentence) or ELAPSED_VERB.search(sentence)
    return bool(past) and not FUTURE.search(sentence)


def states_unknown(text: str) -> bool:
    t = _norm(text)
    return any(p in t for p in UNKNOWN_PHRASES)


def detect_type(text: str) -> str:
    t = _norm(text)
    for typ, words in TYPE_KEYWORDS:
        if any(w in t for w in words):
            return typ
    if any(w in t for w in WAREHOUSE_WORDS) and any(w in t for w in ["wait", "czekam", "warte", "waiting"]):
        return "unloading_delay"
    return "other"


def detect_location(text: str) -> str | None:
    t = _norm(text)
    for m in re.finditer(rf"\b{LOC_PREPS}\s+([\wąćęłńóśźżäöüß\-]+)", t):
        city = resolve_city(m.group(1))
        if city:
            return city
    for token in re.findall(r"[\wąćęłńóśźżäöüß]+", t):
        if token in CITY_ALIASES:
            return CITY_ALIASES[token]
    return None


def detect_certainty(text: str, duration: int | None) -> str:
    if duration is None:
        return "unknown"
    t = _norm(text)
    if any(w in t for w in CONFIRMED_WORDS):
        return "confirmed"
    return "estimated"   # a driver's or warehouse's statement is an estimate unless explicitly confirmed


def detect_urgency(incident_type: str, delay: int | None, text: str) -> str:
    t = _norm(text)
    if incident_type == "accident" or any(w in t for w in ["urgent", "pilne", "pilnie", "dringend", "injured", "ranny"]):
        return "critical"
    if incident_type == "breakdown" or (delay is not None and delay >= 180):
        return "high"
    if delay is None or delay >= 60:
        return "medium"
    return "low"


def extract(text: str) -> dict:
    duration = find_duration_minutes(text)
    if states_unknown(text) and duration is None:
        duration = None
    typ = detect_type(text)
    lang = detect_language(text)
    loc = detect_location(text)
    certainty = detect_certainty(text, duration)
    missing = []
    if duration is None:
        missing.append("delay_minutes")
    if typ == "other":
        missing.append("incident_type")
    at_warehouse = any(w in _norm(text) for w in WAREHOUSE_WORDS)
    details = []
    if at_warehouse:
        details.append("driver is at a warehouse / customer site")
    if states_unknown(text):
        details.append("driver says the duration is unknown")
    summary_dur = f"{duration} min" if duration is not None else "unknown duration"
    return {
        "incident_type": typ,
        "delay_minutes": duration,
        "delay_certainty": certainty,
        "location": loc,
        "urgency": detect_urgency(typ, duration, text),
        "language": lang,
        "summary": f"{typ.replace('_', ' ')}, {summary_dur}" + (f", near {loc}" if loc else ""),
        "details": details,
        "missing_fields": missing,
        "needs_clarification": bool(missing),
    }


CLARIFY = {
    "pl": "Dziękujemy za informację. Prosimy o podanie szacowanego czasu opóźnienia (np. „ok. 2 godziny”) "
          "lub godziny, o której magazyn planuje zakończyć rozładunek.",
    "en": "Thanks for the update. Please send an estimated delay (e.g. \"about 2 hours\") or the time the "
          "site expects to finish.",
    "de": "Danke für die Info. Bitte schicken Sie eine geschätzte Verspätung (z. B. „ca. 2 Stunden“) oder "
          "die Uhrzeit, zu der die Entladung voraussichtlich fertig ist.",
}


def clarification_question(language: str, missing: list[str]) -> str:
    lang = language if language in CLARIFY else "en"
    if "delay_minutes" in missing:
        return CLARIFY[lang]
    return {"pl": "Prosimy o więcej szczegółów: co się stało i jak długo potrwa opóźnienie?",
            "en": "Please tell us what happened and how long the delay will be.",
            "de": "Bitte teilen Sie mit, was passiert ist und wie lange die Verspätung dauert."}[lang]
