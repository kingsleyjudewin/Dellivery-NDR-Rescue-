"""Turns a customer's message into address parts, and matches the words in vocabulary.yaml.

Addresses are parsed here, on this server, so they never have to be sent to an LLM.
"""
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.agent import cities

VOCAB = yaml.safe_load((Path(__file__).parents[2] / "docs/architecture/vocabulary.yaml").read_text())


# ---- text and vocabulary ----

def normalise(text: str) -> str:
    """NFKC, any script's digits to 0-9, trimmed."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in text).strip()


def words(text: str) -> str:
    """The form used for matching: ' lower case words ' with punctuation removed."""
    text = re.sub(r"['’]", "", normalise(text).lower())
    text = "".join(" " if unicodedata.category(c).startswith("P") else c for c in text)
    return f" {' '.join(text.split())} "


def phrases(*groups: str) -> list[str]:
    """Every language's words for the named groups, such as "yes", "slots" or "days.tomorrow"."""
    found: list[str] = []
    for group in groups:
        node = VOCAB
        for key in group.split("."):
            node = node[int(key) if key.isdigit() else key]
        found += _leaves(node)
    return found


def _leaves(node) -> list[str]:
    if isinstance(node, list):
        return node
    return [word for child in node.values() for word in _leaves(child)]


def has_phrase(text: str, candidates: list[str]) -> bool:
    haystack = words(text)
    return any(words(phrase) in haystack for phrase in candidates)


def is_phrase(text: str, candidates: list[str]) -> bool:
    """The whole message is one of the candidates."""
    return words(text) in {words(phrase) for phrase in candidates}


def made_of(text: str, candidates: list[str]) -> bool:
    """The whole message is candidates one after another, with nothing else."""
    said = words(text).split()
    known = [words(phrase).split() for phrase in candidates]
    reached = {0}
    for start in range(len(said)):
        if start in reached:
            reached |= {start + len(phrase) for phrase in known if said[start:start + len(phrase)] == phrase}
    return bool(said) and len(said) in reached


# ---- address parsing ----

@dataclass(frozen=True)
class AddressParts:
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    bad_pincode: bool = False  # a pincode was given, but it is not 6 digits
    city: str | None = None    # only if the customer named one
    timing: str = ""           # parts set aside as being about when, not where

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(name for name in ("line1", "landmark", "pincode") if getattr(self, name) is None)

    @property
    def found(self) -> bool:
        return self.bad_pincode or len(self.missing) < 3 or self.city is not None


PHONE = re.compile(r"(?:\+?91[\s\-]*)?(?<!\d)[6-9](?:[\s\-.]*\d){9}(?!\d)")
PINCODE = re.compile(
    r"(?:(?:pin\s*cod[e]?|pin|पिन\s?कोड|பின்கோடு)\s*(?:number|no\.?)?\s*(?:is|hai|है)?\s*[:=\-]?\s*)?"
    r"(?<![\d/#])(\d{3}[ \-]\d{3}|\d{5,7})(?![\d/])(?:\s*(?:hai|है)(?!\w))?",
    re.IGNORECASE,
)
# "pincode 8000": too short or too long to be caught above, but the pin word says what it was meant to be.
WRONG_LENGTH = re.compile(r"(?<![\w\u0900-\u097f\u0b80-\u0bff])(?:pin\s*cod[e]?|pin|पिन\s?कोड|பின்கோடு)\s*(?:number|no\.?)?"
                          r"\s*(?:is|hai|है)?\s*[:=\-]?\s*(?:\d{1,4}|\d{8,})(?![\d/])(?:\s*(?:hai|है)(?!\w))?", re.IGNORECASE)
# A full stop, comma, newline or similar ends a part. The stop in "No. 5" or "St. John" does not.
SPLIT = re.compile(r"[,;\n।|!?]+|(?<!\bno)(?<!\bst)(?<!\brd)(?<!\bnr)(?<!\bopp)(?<!\bh)\.(?=\s|$)", re.IGNORECASE)
FILLER = re.compile(
    r"^(?:sorry|माफ़ कीजिए|माफ कीजिए|மன்னிக்கவும்|please|pls|thanks|thank you|haan|yes|and|also)(?!\w)"
    r"|(?:the )?(?:address|पता|pata) (?:is )?(?:wrong|incorrect|galat|गलत)(?: hai| tha| है| था)?"
    r"|^call(?: me| on)?$"  # left behind once a phone number is removed
    r"|wrong address|முகவரி தவறு"
    r"|(?:ghar ka |house )?(?:number|no\.?) (?:is |was )?missing(?: tha| hai)?"
    r"|^(?:my |the |mera )?(?:full |correct |new |sahi |naya )?(?:address|पता)(?: is| hai)?(?!\w)"
    r"|^(?:नया|सही) पता|^(?:naya|sahi) pata|^(?:புதிய |சரியான )?முகவரி|^(?:pudhu |puthiya )?(?:mugavari|address)"
    r"|^it(?: i|')s(?!\w)",
    re.IGNORECASE,
)
# "near X": the landmark follows the marker. The marker itself is dropped.
BEFORE_NAME = re.compile(r"(?<!\w)(?:near to|near|nr\.?|land ?mark|lanmark|landmrk)(?!\w)\s*(?:is(?!\w)|hai(?!\w)|[:\-])?\s*", re.IGNORECASE)
# "behind X": the marker carries meaning, so it stays in the landmark.
KEPT_BEFORE_NAME = re.compile(r"(?<!\w)(?:behind|opposite to|opposite|opp\.?|next to|beside|in front of)(?!\w)", re.IGNORECASE)
# "X ke paas": the landmark comes before the marker.
AFTER_NAME = re.compile(r"(?<!\w)(?:ke paas|ke pass|के पास|அருகில்|அருகே|pakkathula|பக்கத்தில்)(?!\w)", re.IGNORECASE)
KEPT_AFTER_NAME = re.compile(r"(?<!\w)(?:ke peeche|ke samne|के पीछे|के सामने|எதிரில்|பின்புறம்)(?!\w)", re.IGNORECASE)
# Where a house part starts, so "near the temple house 14" can be split.
HOUSE_START = re.compile(r"(?<!\w)(?:flat|flatt|house|plot|door no|h\.? ?no|makaan|makan|मकान|வீட்டு)(?!\w)", re.IGNORECASE)
# The last word of a house part, so "sector 21 reliance fresh ke paas" can be split.
LINE_END = re.compile(
    r"\d|^(?:nagar|colony|road|street|lane|cross|apartments?|society|extension|layout|sector|block|phase|gali|theru|"
    r"gardens?|compound|residency|towers|enclave|nivas|villa|complex|chowk|marg|vihar|नगर|कॉलोनी|गली|தெரு|நகர்)$",
    re.IGNORECASE,
)
HOUSE_SHAPE = re.compile(r"#\s?\d+|\b[A-Za-z]-\d+\b|\b\d+/\d+\b")
# What is left around a pincode once its digits are taken out: "pin hai", "my pincode is".
PIN_WORDS = re.compile(r"(?:(?:my|mera|the|pin|code|pincode|number|no|is|hai|पिन|कोड|पिनकोड|है|பின்கோடு)\.?\s*)+", re.IGNORECASE)
TIME_WORDS = ["am", "pm", "oclock", "baje", "बजे", "மணிக்கு", "மணி"]


def parse_address(text: str) -> AddressParts:
    text = PHONE.sub(" ", normalise(text))
    text, pincode, bad_pincode = _take_pincode(text)
    line_parts, landmark, city, timing = [], None, None, []
    for segment in SPLIT.split(text):
        segment = _clean(segment)
        if named := cities.known(segment):
            city = named
            continue
        line, mark = _split_landmark(segment)
        landmark = landmark or mark
        line, named = cities.trailing(line)
        city = named or city
        if line and not _is_chatter(line):
            line_parts.append(line)
        elif line and not PIN_WORDS.fullmatch(line):
            timing.append(line)
    line1 = ", ".join(line_parts)
    return AddressParts(line1 if _is_house_line(line_parts) else None, landmark, pincode, bad_pincode, city, " ".join(timing))


def has_address_signal(text: str) -> bool:
    """A hint that the message holds an address. Not a guarantee: see "Known limits" in ARCHITECTURE.md."""
    text = PHONE.sub(" ", normalise(text))
    return bool(has_phrase(text, phrases("address_words")) or HOUSE_SHAPE.search(text) or PINCODE.search(text))


def _take_pincode(text: str) -> tuple[str, str | None, bool]:
    """Remove pincodes from the text. The last one given wins."""
    wrong_length = bool(WRONG_LENGTH.search(text))
    text = WRONG_LENGTH.sub(" , ", text)
    matches = list(PINCODE.finditer(text))
    if not matches:
        return text, None, wrong_length
    digits = re.sub(r"\D", "", matches[-1].group(1))
    valid = len(digits) == 6 and digits[0] != "0"
    return PINCODE.sub(" , ", text), digits if valid else None, not valid


def _clean(segment: str) -> str:
    previous = None
    while segment != previous:  # "Sorry it is ..." has two fillers
        previous = segment
        segment = FILLER.sub("", segment.strip(" \t:-–—.")).strip(" \t:-–—.")
    return segment


def _split_landmark(segment: str) -> tuple[str, str | None]:
    """Return (house line part, landmark) for one segment."""
    if marker := BEFORE_NAME.search(segment) or KEPT_BEFORE_NAME.search(segment):
        start = marker.end() if marker.re is BEFORE_NAME else marker.start()
        name, rest = segment[start:], ""
        if house := HOUSE_START.search(name):
            name, rest = name[:house.start()], name[house.start():]
        line = f"{segment[:marker.start()]} {rest}"
        return _clean(line), _clean(name) or None
    if marker := KEPT_AFTER_NAME.search(segment):
        return "", _clean(segment[:marker.end()])
    if marker := AFTER_NAME.search(segment):
        tokens = segment[:marker.start()].split()
        ends = [i for i, token in enumerate(tokens) if LINE_END.search(token)]
        cut = ends[-1] + 1 if ends and ends[-1] + 1 < len(tokens) else 0
        return " ".join(tokens[:cut]), " ".join(tokens[cut:]) or None
    return segment, None


def _is_chatter(part: str) -> bool:
    """A part about days, times or the pincode's label, with nothing that looks like an address."""
    if PIN_WORDS.fullmatch(part):
        return True
    timed = has_phrase(part, phrases("days", "weekdays", "slots") + TIME_WORDS)
    return timed and not (HOUSE_SHAPE.search(part) or has_phrase(part, phrases("address_words")))


def _is_house_line(parts: list[str]) -> bool:
    """Stray words such as "bhaiya" must not become a house line."""
    return any(
        HOUSE_SHAPE.search(part) or re.match(r"\d", part) or HOUSE_START.search(part)
        or has_phrase(part, phrases("address_words"))
        for part in parts
    )
