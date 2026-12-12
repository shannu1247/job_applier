"""Cold email pipeline with a scripted LLM: fact selection, 2 stages, retries, fallbacks."""

from datetime import date

import pytest

from app.agents.cold_email import (
    POLISH_PROMPT,
    WRITE_PROMPT,
    EmailParts,
    JobBrief,
    Person,
    build_facts,
    generate_email,
    signature,
    structure_check,
    year_of_study,
)
from app.agents.matcher import JobFacts, score_match
from app.llm.base import LLMResult
from tests.fixtures.candidate import CANDIDATE, PERSON

TODAY = date(2026, 12, 6)
JOB = JobBrief(
    company="Nimbus Labs", title="Backend Engineering Intern", recruiter_name="Priya Raman",
    location="Pune", responsibilities=["Build REST APIs with Python and FastAPI"],
    required_skills=["Python", "FastAPI", "PostgreSQL", "Git"], preferred_skills=["Docker"],
    description="Nimbus Labs builds billing software. Python, FastAPI and Postgres required.",
)  # fmt: skip

GOOD_BODY = (
    "I am Ada Lovelace, a final-year B.Tech student in Computer Science at IIIT Nagpur, writing "
    "about the Backend Engineering Intern role. I worked as a Software Engineering Intern at "
    "Acme Analytics with Python, FastAPI and PostgreSQL.\n\n"
    "There I built reporting APIs that 3 teams used, and my Billing API project runs on FastAPI "
    "and PostgreSQL with Redis for caching, close to the API work in your post. I have also "
    "built Heisenbug, an agent in Python.\n\n"
    "My resume is attached. Thank you for your time and consideration."
)


def parts(body=GOOD_BODY, subject="Backend intern: FastAPI and PostgreSQL work",
          sign_off="Regards,") -> dict:  # fmt: skip
    return {"subject": subject, "greeting": "Hi Priya,", "body": body, "sign_off": sign_off}


class ScriptedLLM:
    name = "scripted"
    model = "scripted-model"

    def __init__(self, answers: list[dict]):
        self.answers = list(answers)
        self.calls: list[dict] = []

    def complete_structured(self, *, system, user, schema, prompt_version):
        self.calls.append({"system": system, "user": user, "v": prompt_version})
        return LLMResult(schema.model_validate(self.answers.pop(0)), self.model, 100, 50, 10, 1)


@pytest.fixture
def facts():
    jf = JobFacts(JOB.required_skills, JOB.preferred_skills, None, None, "internship",
                  "onsite", "Pune")  # fmt: skip
    return build_facts(PERSON, CANDIDATE, score_match(CANDIDATE, jf, TODAY), JOB, TODAY)


# ------------------------------------------------------------------ facts


def test_facts_pick_best_matching_items(facts):
    assert facts.lines[0] == "Name: Ada Lovelace"
    assert facts.lines[1] == ("Studies (paragraph 1): B.Tech in Computer Science at IIIT Nagpur, "
                              "graduating 2027; final-year student")  # fmt: skip
    # Paragraph 1: experience in one breath, no details.
    assert facts.lines[2].endswith("Software Engineering Intern at Acme Analytics "
                                   "(Python, FastAPI, PostgreSQL)")  # fmt: skip
    assert "3 teams" not in facts.lines[2]
    assert facts.lines[3] == (
        "Relevant skills for this role (paragraph 2): Python, FastAPI, PostgreSQL"
    )
    assert facts.lines[4].startswith("Relevant work (paragraph 2): Software Engineering Intern at "
                                     "Acme Analytics (May 2025 – Jul 2025). Built internal")  # fmt: skip
    # Billing API shares more of the post's skills than Heisenbug.
    assert facts.lines[5].startswith(
        'Relevant project (paragraph 2): "Billing API": built with FastAPI, PostgreSQL, Redis.'
    )
    # The rest goes into one short "other work" line.
    assert facts.lines[6] == ('Other work, one short line (paragraph 2): "Heisenbug" (Python, '
                              'LangGraph, Docker); "Job Applier" (React, TypeScript, FastAPI)')  # fmt: skip
    assert facts.lines[7] == "Resume (paragraph 3): attached to the email"
    assert "Recruiter name: Priya Raman" in facts.job_block


def test_signature_is_built_from_profile():
    assert signature(PERSON) == (
        "Ada Lovelace\nPhone: +91 98765 43210\nGitHub: https://github.com/adalove"
    )
    assert signature(Person(full_name="Ada")) == "Ada"


@pytest.mark.parametrize(
    ("degree", "grad", "today", "year"),
    [
        ("B.Tech", 2027, date(2026, 12, 6), "final-year"),
        ("B.Tech", 2028, date(2026, 12, 6), "3rd-year"),
        ("B.Tech", 2027, date(2026, 5, 6), "3rd-year"),  # before July: still the year before
        ("BE", 2030, date(2026, 8, 1), "1st-year"),
        ("M.Tech", 2027, date(2026, 12, 6), "final-year"),
        ("B.Sc", 2028, date(2026, 12, 6), "2nd-year"),
        ("B.Tech", 2025, date(2026, 12, 6), None),  # already graduated
        ("PhD", 2027, date(2026, 12, 6), None),  # unknown course length: say nothing
        (None, 2027, date(2026, 12, 6), None),
    ],
)
def test_year_of_study(degree, grad, today, year):
    assert year_of_study(degree, grad, today) == year


def test_structure_check():
    assert structure_check("Hi Priya,\n\nOne.\n\nTwo.\n\nThree.\n\nRegards,").ok
    two = structure_check("Hi Priya,\n\nOne.\n\nTwo.\n\nRegards,")
    assert not two.ok and "found 2" in two.message


# ------------------------------------------------------------------ pipeline


def test_two_stages_and_polished_version_wins(facts):
    polished = parts(subject="FastAPI and PostgreSQL intern for Nimbus Labs")
    llm = ScriptedLLM([parts(), polished])
    g = generate_email(llm, facts, "natural", PERSON.full_name)
    assert g.ok and g.rounds == 1 and g.llm_calls == 2
    assert g.subject == "FastAPI and PostgreSQL intern for Nimbus Labs"
    assert g.message.startswith("Hi Priya,\n\nI am Ada") and g.message.endswith("\n\nRegards,")
    assert len(g.message.split("\n\n")) == 5  # greeting, 3 paragraphs, sign-off
    write, polish = llm.calls
    assert (write["v"], polish["v"]) == (WRITE_PROMPT, POLISH_PROMPT)
    assert "<facts>\n- Name: Ada Lovelace" in write["user"] and "<job>" in write["user"]
    assert "I hope this email finds you well" in write["system"]  # banned list is given
    assert "EXACTLY 3 paragraphs" in write["system"]
    assert write["system"].endswith("Natural: formal but warm, plain everyday words, like a "
                                    "polite note to a person you respect.\n")  # fmt: skip
    assert '"subject":"Backend intern: FastAPI and PostgreSQL work"' in polish["user"]


def test_first_draft_kept_when_polish_breaks_a_rule(facts):
    bad = parts(
        body=GOOD_BODY.replace(
            "My resume is attached.", "I hope this email finds you well. My resume is attached."
        )
    )
    g = generate_email(ScriptedLLM([parts(), bad]), facts, "direct", PERSON.full_name)
    assert g.ok and g.llm_calls == 2 and "finds you well" not in g.message


def test_failed_checks_are_fed_back_and_retried(facts):
    invented = parts(body=GOOD_BODY.replace("Redis", "Kubernetes"))
    llm = ScriptedLLM([invented, invented, parts(), parts()])
    g = generate_email(llm, facts, "technical", PERSON.full_name)
    assert g.ok and g.rounds == 2 and g.llm_calls == 4
    retry_prompt = llm.calls[2]["user"]
    assert "Your last draft failed these checks" in retry_prompt
    assert "Not in your facts or the post: Kubernetes" in retry_prompt


def test_gives_up_after_three_rounds_with_best_draft(facts):
    short = parts(body="I'm Ada. Resume attached.")
    worse = parts(body="I'm Ada, I hope this email finds you well. [Company] uses Kubernetes.")
    llm = ScriptedLLM([worse, short] * 3)
    g = generate_email(llm, facts, "natural", PERSON.full_name)
    assert not g.ok and g.rounds == 3 and g.llm_calls == 6
    failed = [c.key for c in g.checks if not c.ok]
    assert failed == ["length", "structure"]  # the draft with the fewest problems is kept


def test_name_in_sign_off_is_removed(facts):
    llm = ScriptedLLM([parts(sign_off="Best regards,\nAda Lovelace")] * 2)
    g = generate_email(llm, facts, "natural", PERSON.full_name)
    assert g.message.endswith("\n\nBest regards,")


def test_unknown_style(facts):
    with pytest.raises(ValueError):
        generate_email(ScriptedLLM([]), facts, "funny", PERSON.full_name)


def test_parts_schema_is_strict_compatible():
    from app.llm.base import strict_json_schema

    s = strict_json_schema(EmailParts)
    assert s["required"] == ["subject", "greeting", "body", "sign_off"]


def test_without_resume_the_email_must_not_mention_an_attachment():
    jf = JobFacts(JOB.required_skills, [], None, None, "internship", "onsite", "Pune")
    m = score_match(CANDIDATE, jf, TODAY)
    f = build_facts(PERSON, CANDIDATE, m, JOB, TODAY, resume_attached=False)
    assert f.lines[-1].startswith("Resume: NOT attached")


def test_content_check():
    from app.agents.cold_email import content_check

    facts = [
        "Experience, short (paragraph 1, role + company + stack only, no details): "
        "Software Engineering Intern at Acme Analytics (Python, FastAPI)",
        'Relevant project (paragraph 2): "Billing API": built with FastAPI.',
        'Other work, one short line (paragraph 2): "Heisenbug" (Python); "Job Applier" (React)',
    ]
    ok = content_check("At Acme Analytics I built APIs. I also built the Billing API.", facts)
    assert ok.ok
    twice = content_check("I built the Billing API. Other work: Heisenbug and Billing API.", facts)
    assert not twice.ok and "Billing API" in twice.message
    inside = content_check("During my internship I built the Job Applier dashboard.", facts)
    assert not inside.ok and "Job Applier" in inside.message
    at_company = content_check("At Acme Analytics I built Heisenbug.", facts)
    assert not at_company.ok
