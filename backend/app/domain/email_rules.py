"""Rules every cold email must pass. Checked by code, never by the LLM.

- Length: greeting + message + sign-off between 60 and 120 words. The signature
  block (name, phone, links) is not counted.
- Subject: 1 to 9 words.
- No banned phrases (case-insensitive and fuzzy, so small rewordings are caught).
  Edit BANNED_PHRASES below to change the list.
- No placeholders such as [Company] or {name}.
- Fact check: every tech word, proper name and number in the email must appear in
  the facts given to the writer (your profile/resume) or in the job post.
"""

import re
from difflib import SequenceMatcher

from pydantic import BaseModel

from app.domain.skills import IMPLIES, RELATED, SKILL_ALIASES, canonical_skill

MIN_WORDS = 60
MAX_WORDS = 120
MAX_SUBJECT_WORDS = 9
# Follow-ups are shorter: a polite reminder, no new claims.
FOLLOWUP_MIN_WORDS = 25
FOLLOWUP_MAX_WORDS = 100

BANNED_PHRASES: list[str] = [
    "I hope this email finds you well",
    "I hope this message finds you well",
    "I hope you are doing well",
    "I am writing to express my interest",
    "I am writing to apply",
    "I am excited to apply",
    "I am thrilled",
    "passionate about",
    "to whom it may concern",
    "dear sir or madam",
    "dear hiring manager",
    "perfect fit",
    "ideal candidate",
    "great fit for your team",
    # A thank-you line is allowed: your email format ends with one (2026-12-11).
    "please find attached",
    "looking forward to hearing from you",
    "I would love the opportunity",
    "I am confident that",
    "hit the ground running",
    "team player",
    "go-getter",
    "think outside the box",
    "synergy",
    "leverage my skills",
    "fast-paced environment",
    "dynamic team",
    "esteemed organization",
    "reputed company",
    "do the needful",
    "kindly",
]
FUZZY_RATIO = 0.88  # how close a rewording must be to count as the banned phrase


class Check(BaseModel):
    key: str
    ok: bool
    message: str


# ------------------------------------------------------------------ words


def count_words(text: str) -> int:
    """Words = whitespace-separated pieces with at least one letter or digit."""
    return sum(1 for w in text.split() if re.search(r"[A-Za-z0-9]", w))


def _norm_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("’", "'"))


def find_banned(text: str, phrases: list[str] = BANNED_PHRASES) -> list[str]:
    words = _norm_words(text)
    joined = " " + " ".join(words) + " "
    hits: list[str] = []
    for phrase in phrases:
        target_words = _norm_words(phrase)
        target = " ".join(target_words)
        if f" {target} " in joined:
            hits.append(phrase)
            continue
        n = len(target_words)
        if n < 3:  # short phrases: exact only, fuzzy would hit ordinary words
            continue
        found = False
        for size in (n - 1, n, n + 1):
            for i in range(0, max(0, len(words) - size) + 1):
                window = " ".join(words[i : i + size])
                if SequenceMatcher(None, window, target).ratio() >= FUZZY_RATIO:
                    found = True
                    break
            if found:
                hits.append(phrase)
                break
    return hits


_PLACEHOLDER = re.compile(
    r"\[[^\]\n]{1,40}\]|\{[^}\n]{1,40}\}|<[^>\n]{1,40}>|\bX{3,}\b|\bTBD\b|lorem ipsum", re.I
)


def find_placeholders(text: str) -> list[str]:
    return sorted({m.group() for m in _PLACEHOLDER.finditer(text)})


# ------------------------------------------------------------------ fact check

# Capitalised words that are not claims (greetings, sign-offs, days, months, common words).
_COMMON = {
    "i", "i'm", "i've", "i'd", "i'll", "hi", "hello", "hey", "dear", "thanks", "thank", "best",
    "regards", "cheers", "sincerely", "warm", "warmly", "kind", "ok", "cv", "resume", "email",
    "linkedin", "github", "portfolio", "mr", "ms", "mrs", "dr", "team", "monday", "tuesday",
    "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march",
    "april", "may", "june", "july", "august", "september", "october", "november", "december",
    "english", "p.s", "ps", "re", "fyi", "api", "apis", "ui", "ux",
}  # fmt: skip

# Tech words that are also everyday English: only checked when written with a capital.
_AMBIGUOUS = {
    "go", "rest", "spring", "express", "swift", "lambda", "spark", "shell", "testing", "cloud",
    "oracle", "excel", "react", "node", "flask", "rails", "c", "r", "d", "v", "dart", "ruby",
}  # fmt: skip

_EXTRA_TECH = {
    "python", "java", "javascript", "typescript", "rust", "kotlin", "scala", "php", "perl",
    "sql", "html", "css", "linux", "git", "redis", "kafka", "hadoop", "airflow", "flutter",
    "graphql", "grpc", "terraform", "ansible", "jenkins", "mongodb", "firebase", "figma",
    "tableau", "docker", "kubernetes", "fastapi", "django", "postgresql", "mysql", "sqlite",
    "pandas", "numpy", "pytorch", "tensorflow", "keras", "langchain", "langgraph", "aws", "gcp",
    "azure", "celery", "rabbitmq", "elasticsearch", "nginx", "vue", "angular", "svelte",
    "nextjs", "tailwind", "bigquery", "snowflake", "dbt", "powerbi", "matlab", "unity",
}  # fmt: skip


def _known_tech() -> set[str]:
    words = set(_EXTRA_TECH) | set(SKILL_ALIASES) | set(SKILL_ALIASES.values())
    for table in (IMPLIES, RELATED):
        words |= set(table)
        for v in table.values():
            words |= v
    return {w for w in words if " " not in w and len(w) > 1} - _AMBIGUOUS


KNOWN_TECH = _known_tech()

# Claims written in lower case that single-word checks miss: degrees, fields of study and
# multi-word skills. Each must appear in the facts or the post when the email uses it.
_DEGREE_FIELD_PHRASES = {
    "computer science", "computer engineering", "information technology", "data science",
    "artificial intelligence", "electronics", "electrical engineering", "mechanical engineering",
    "civil engineering", "chemical engineering", "mathematics", "statistics", "physics",
    "b.tech", "btech", "b.e.", "m.tech", "mtech", "m.s.", "mba", "bca", "mca", "b.sc", "m.sc",
    "phd", "ph.d", "bachelor's", "master's",
}  # fmt: skip
CLAIM_PHRASES = _DEGREE_FIELD_PHRASES | {
    w
    for w in set(SKILL_ALIASES.values()) | set(IMPLIES) | set(RELATED)
    if " " in w and w not in {"rest api"}
}

_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#.'’/-]*")


def _strip(tok: str) -> str:
    tok = tok.replace("’", "'").rstrip(".,'/-")
    return tok[:-2] if tok.lower().endswith("'s") else tok


def _sentence_starts(text: str) -> set[int]:
    starts = {0}
    for m in re.finditer(r"[.!?:]\s+|\n+\s*", text):
        starts.add(m.end())
    return starts


def _allowed(term: str, allowed_lower: str, allowed_skills: set[str]) -> bool:
    t = term.lower()
    if t in _COMMON or canonical_skill(t) in allowed_skills:
        return True
    return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", allowed_lower) is not None


def unsupported_terms(text: str, allowed_text: str, allowed_skills: set[str]) -> list[str]:
    """Names, tech words and numbers in `text` that are not backed by `allowed_text`."""
    allowed_lower = allowed_text.lower().replace("’", "'")
    allowed_digits = re.sub(r"(?<=\d),(?=\d)", "", allowed_lower)
    starts = _sentence_starts(text)
    bad: list[str] = []

    # Stand-alone numbers only: the "8" in "k8s" or "S3" is part of a word, checked below.
    for m in re.finditer(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?(?![A-Za-z])", text):
        num = m.group().rstrip(".,")
        plain = num.replace(",", "")
        if not re.search(r"(?<![\d.])" + re.escape(plain) + r"(?![\d])", allowed_digits):
            bad.append(num)

    for m in _TOKEN.finditer(text):
        tok = _strip(m.group())
        if not tok or tok[0].isdigit():
            continue
        low = tok.lower()
        techy = bool(re.search(r"[a-z][A-Z]|[A-Za-z]\d|[+#]", tok)) or (
            tok.isupper() and len(tok) > 1
        )
        capital = tok[0].isupper()
        at_start = m.start() in starts
        if techy or (capital and not at_start) or low in KNOWN_TECH:
            if not _allowed(tok, allowed_lower, allowed_skills):
                bad.append(tok)
    text_lower = text.lower().replace("’", "'")
    for phrase in CLAIM_PHRASES:
        pattern = r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])"
        if re.search(pattern, text_lower) and not _allowed(phrase, allowed_lower, allowed_skills):
            already = any(b.lower() in phrase.split() for b in bad)
            if not already:
                bad.append(phrase)
    return sorted(set(bad), key=str.lower)


# ------------------------------------------------------------------ all checks


def check_email(
    subject: str,
    message: str,
    allowed_text: str,
    allowed_skills: set[str],
    *,
    min_words: int = MIN_WORDS,
    max_words: int = MAX_WORDS,
    max_subject_words: int = MAX_SUBJECT_WORDS,
) -> list[Check]:
    words = count_words(message)
    subject_words = count_words(subject)
    banned = find_banned(f"{subject}\n{message}")
    holes = find_placeholders(f"{subject}\n{message}")
    unknown = unsupported_terms(f"{subject}\n{message}", allowed_text, allowed_skills)
    return [
        Check(key="length", ok=min_words <= words <= max_words,
              message=f"{words} words (must be {min_words}–{max_words}; greeting + message + "
                      "sign-off, signature not counted)"),
        Check(key="subject", ok=1 <= subject_words <= max_subject_words,
              message=f"Subject has {subject_words} words (max {max_subject_words})"),
        Check(key="banned", ok=not banned,
              message="No banned phrases" if not banned
              else "Banned phrase: " + "; ".join(f'"{b}"' for b in banned)),
        Check(key="placeholders", ok=not holes,
              message="No placeholders" if not holes else "Placeholder left: " + ", ".join(holes)),
        Check(key="facts", ok=not unknown,
              message="Every name, skill and number comes from your profile or the post"
              if not unknown else "Not in your facts or the post: " + ", ".join(unknown)),
    ]  # fmt: skip
