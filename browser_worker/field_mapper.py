"""Decide what goes into each form field. Fixed rules only: predictable and testable.

A field is filled only when its label clearly asks for something in your profile.
Everything else is left empty and marked "needs you", including on purpose:
- sensitive questions (gender, race, veteran, disability, ...): only you answer these
- legal / money questions (work authorisation, sponsorship, salary, notice period)
- cover letters and free-text questions
The app never guesses an answer it cannot prove from your profile.
"""

import re
from dataclasses import dataclass

# Profile keys the API sends (all optional strings).
PROFILE_KEYS = (
    "first_name", "last_name", "full_name", "email", "phone", "linkedin", "github",
    "portfolio", "location", "city", "college", "degree", "discipline", "graduation_year",
    "current_company", "current_title",
)  # fmt: skip

SOURCE_PROFILE = "profile"
SOURCE_RESUME = "resume"
SOURCE_NEEDS_YOU = "needs_you"
SOURCE_SENSITIVE = "sensitive"
SOURCE_YOU = "you"  # a value you typed in the review screen


@dataclass(frozen=True)
class FieldInfo:
    type: str  # text, email, tel, url, number, textarea, select, radio, checkbox, file, date
    label: str = ""
    name: str = ""
    html_id: str = ""
    autocomplete: str = ""


@dataclass(frozen=True)
class Mapping:
    key: str | None  # profile key, "resume", or None
    source: str
    note: str = ""


def _norm(text: str) -> str:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)  # firstName -> first Name
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


_SENSITIVE = re.compile(
    r"\b(gender|sex|race|racial|ethnic\w*|veteran|disabilit\w*|sexual orientation|pronoun\w*|"
    r"religio\w*|caste|marital|date of birth|birth ?date|age)\b"
)
_NEEDS_YOU = [
    (re.compile(r"\b(sponsor\w*|visa|authori[sz]\w*|work permit|right to work|citizenship)\b"),
     "Work authorisation: answer this yourself."),
    (re.compile(r"\b(salary|compensation|ctc|pay|notice period|start date"
                r"|joining date|available)\b"),
     "Salary or dates: answer this yourself."),
    (re.compile(r"\bcover ?letter\b"), "Cover letter: add one yourself if you want."),
    (re.compile(r"\b(how did you (hear|find)|referr\w*|source)\b"), "Answer this yourself."),
]  # fmt: skip

# (pattern on the normalised label/name/id, profile key). First match wins.
_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(resume|cv|curriculum vitae)\b"), "resume"),
    (re.compile(r"\b(first|given|fore) ?name\b|\bfname\b"), "first_name"),
    (re.compile(r"\b(last|family|sur) ?name\b|\blname\b|\bsurname\b"), "last_name"),
    (re.compile(r"\b(full|legal|your) name\b|^name$|^name \*$|^candidate name$"), "full_name"),
    (re.compile(r"\be ?mail\b"), "email"),
    (re.compile(r"\b(phone|mobile|telephone|contact number|cell)\b"), "phone"),
    (re.compile(r"\blinked ?in\b"), "linkedin"),
    (re.compile(r"\bgit ?hub\b"), "github"),
    (re.compile(r"\b(portfolio|personal (web)?site|website|blog|other (url|link|website))\b"),
     "portfolio"),
    (re.compile(r"\b(current|present|most recent) (company|employer|organi[sz]ation)\b|^org$|"
                r"^company$|^employer$"), "current_company"),
    (re.compile(r"\b(current|present|most recent) (job )?(title|role|position|designation)\b"),
     "current_title"),
    (re.compile(r"\b(university|college|school|institution|institute)\b"), "college"),
    (re.compile(r"\b(discipline|major|field of study|specializ\w*|specialis\w*|branch)\b"),
     "discipline"),
    (re.compile(r"\bdegree\b|\bqualification\b"), "degree"),
    (re.compile(r"\b(graduation|grad|passing out|completion) (year|date)\b|\byear of graduation\b"),
     "graduation_year"),
    (re.compile(r"^city$|\bcurrent city\b|\bcity of residence\b"), "city"),
    (re.compile(r"\b(location|where are you (based|located)|current location)\b"), "location"),
]  # fmt: skip

_AUTOCOMPLETE = {
    "given-name": "first_name", "family-name": "last_name", "name": "full_name",
    "email": "email", "tel": "phone", "tel-national": "phone", "organization": "current_company",
    "organization-title": "current_title", "address-level2": "city", "url": "portfolio",
}  # fmt: skip


def map_field(f: FieldInfo, known_names: dict[str, str] | None = None) -> Mapping:
    """Profile key for a form field, or a reason why it is left for you."""
    label = _norm(f.label)
    ident = _norm(f"{f.name} {f.html_id}")
    hay = f"{label} | {ident}"

    if _SENSITIVE.search(label) or _SENSITIVE.search(ident):
        return Mapping(None, SOURCE_SENSITIVE, "Personal question: only you answer this.")
    for pattern, note in _NEEDS_YOU:
        if pattern.search(label):
            return Mapping(None, SOURCE_NEEDS_YOU, note)

    # Site-specific field names (adapters) are exact and beat label guessing.
    for raw in (f.name, f.html_id):
        if known_names and raw in known_names:
            key = known_names[raw]
            return Mapping(key, SOURCE_RESUME if key == "resume" else SOURCE_PROFILE)

    if f.type == "file":
        if re.search(r"\b(resume|cv)\b", hay):
            return Mapping("resume", SOURCE_RESUME)
        return Mapping(None, SOURCE_NEEDS_YOU, "File upload: add it yourself if needed.")
    if f.type in ("radio", "checkbox"):
        return Mapping(None, SOURCE_NEEDS_YOU, "Choose this yourself.")

    if f.autocomplete in _AUTOCOMPLETE:
        return Mapping(_AUTOCOMPLETE[f.autocomplete], SOURCE_PROFILE)
    for target in (label, ident):
        for pattern, key in _RULES:
            if key != "resume" and pattern.search(target):
                return Mapping(key, SOURCE_PROFILE)
    if f.type == "email":
        return Mapping("email", SOURCE_PROFILE)
    if f.type == "tel":
        return Mapping("phone", SOURCE_PROFILE)
    note = "Question for you." if f.type == "textarea" else "Not in your profile: fill it in."
    return Mapping(None, SOURCE_NEEDS_YOU, note)


def pick_option(options: list[str], wanted: str) -> str | None:
    """The select/radio option that matches a value: exact, then contained, case-insensitive."""
    w = _norm(wanted)
    if not w:
        return None
    normed = [(o, _norm(o)) for o in options]
    for o, n in normed:
        if n == w:
            return o
    for o, n in normed:
        if n and (w in n.split() or (len(w) > 2 and w in n) or (len(n) > 2 and n in w)):
            return o
    return None
