"""Cold email rules: word count, banned phrases (fuzzy), placeholders, fact check."""

import pytest

from app.domain.email_rules import (
    MAX_WORDS,
    MIN_WORDS,
    check_email,
    count_words,
    find_banned,
    find_placeholders,
    unsupported_terms,
)

FACTS = """Name: Ada Lovelace
Education: B.Tech in Computer Science at IIIT Nagpur, graduating 2027
Skills that match this job: Python, FastAPI, PostgreSQL
Project "Heisenbug": built with Python, LangGraph. Cut triage time by about 40% on 50 issues.
Work: Software Engineering Intern at Acme Analytics. Built APIs used by 3 teams.
Company: Nimbus Labs
Role: Backend Engineering Intern
Recruiter name: Priya Raman
Stipend 1,20,000 per year for 1200 users"""
SKILLS = {"python", "fastapi", "postgresql", "langgraph"}


def unknown(text: str) -> list[str]:
    return unsupported_terms(text, FACTS, SKILLS)


# ------------------------------------------------------------------ words


@pytest.mark.parametrize(
    "text, n",
    [
        ("Hi Priya,\n\nI'm Ada — a student.\n\nThanks,", 7),  # the dash is not a word
        ("FastAPI/PostgreSQL, 3 teams.", 3),
        ("", 0),
    ],
)
def test_count_words(text, n):
    assert count_words(text) == n


def message(words: int) -> str:
    return "Hi Priya,\n\n" + " ".join(["word"] * (words - 3)) + "\n\nThanks,"


@pytest.mark.parametrize("n, ok", [(MIN_WORDS - 1, False), (MIN_WORDS, True),
                                   (MAX_WORDS, True), (MAX_WORDS + 1, False)])  # fmt: skip
def test_length_limits(n, ok):
    [length] = [c for c in check_email("Backend intern", message(n), FACTS, SKILLS)
                if c.key == "length"]  # fmt: skip
    assert length.ok is ok and f"{n} words" in length.message


def test_subject_limit():
    checks = {c.key: c for c in check_email("one two three four five six seven eight nine ten",
                                            message(80), FACTS, SKILLS)}  # fmt: skip
    assert checks["subject"].ok is False


# ------------------------------------------------------------------ banned phrases


@pytest.mark.parametrize(
    "text",
    [
        "I hope this email finds you well.",
        "i HOPE this email finds you WELL",
        "I hope this mail finds you well.",  # fuzzy: small rewording
        "I hope this e-mail finds you well",
        "I’m writing to express my interest in the role",  # curly apostrophe, I'm vs I am
        "I am passionate about backend work",
        "Kindly let me know.",
    ],
)
def test_banned_phrases_are_caught(text):
    assert find_banned(text)


@pytest.mark.parametrize(
    "text",
    [
        "I'm writing a parser in Python.",
        "I hope we can talk this week.",
        "Thank you for reading.",
        "The kind of work your team does is close to mine.",
    ],
)
def test_ordinary_sentences_are_not_banned(text):
    assert find_banned(text) == []


def test_placeholders():
    assert find_placeholders("Hi [Recruiter Name], about {company} <role>") == [
        "<role>", "[Recruiter Name]", "{company}"]  # fmt: skip
    assert find_placeholders("Hi Priya, the role in Pune.") == []


# ------------------------------------------------------------------ fact check


def test_facts_from_profile_and_post_pass():
    text = ("Hi Priya,\n\nI'm Ada, a B.Tech Computer Science student at IIIT Nagpur. At Acme "
            "Analytics I built APIs with FastAPI and PostgreSQL used by 3 teams. My project "
            "Heisenbug cut triage time by about 40%. I'd like to join Nimbus Labs as a Backend "
            "Engineering Intern.\n\nThanks,")  # fmt: skip
    assert unknown(text) == []


@pytest.mark.parametrize(
    "text, bad",
    [
        ("I built it with Kubernetes and Python.", ["Kubernetes"]),
        ("I deployed it on kubernetes.", ["kubernetes"]),  # lowercase tech word still checked
        ("I also used k8s.", ["k8s"]),
        ("It cut time by 60%.", ["60"]),
        ("I worked at Google last summer.", ["Google"]),
        ("Over 5,000 users.", ["5,000"]),
        ("I know C++ well.", ["C++"]),
    ],
)
def test_invented_facts_are_flagged(text, bad):
    assert unknown(text) == bad


@pytest.mark.parametrize(
    "text",
    [
        "Building tools is what I enjoy.",  # capital only because it starts a sentence
        "I react quickly to feedback.",  # everyday word that is also a framework name
        "Thanks, Ada",
        "I'd value a short call on Monday.",
        "1,200 users and 1200 users.",  # thousands separators match either way
        "Nimbus Labs's platform.",  # possessive
    ],
)
def test_ordinary_words_are_not_flagged(text):
    assert unknown(text) == []


def test_implied_skill_name_counts_through_aliases():
    assert unknown("I used Postgres daily.") == []  # alias of PostgreSQL


@pytest.mark.parametrize(
    "text, bad",
    [
        ("I'm an electronics student.", ["electronics"]),
        ("I'm a b.tech student in mechanical engineering.", ["mechanical engineering"]),
        ("I have done machine learning work.", ["machine learning"]),
    ],
)
def test_lowercase_degree_field_and_skill_claims_are_checked(text, bad):
    assert unknown(text) == bad


def test_lowercase_claims_backed_by_facts_pass():
    assert unknown("I'm a computer science student doing a b.tech.") == []
