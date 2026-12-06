"""Cold email pipeline with a scripted LLM: fact selection, 2 stages, retries, fallbacks."""

from datetime import date

import pytest

from app.agents.cold_email import (
    POLISH_PROMPT,
    WRITE_PROMPT,
    EmailParts,
    JobBrief,
    build_facts,
    generate_email,
    signature,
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
    "I'm Ada, a B.Tech Computer Science student at IIIT Nagpur graduating in 2027, writing about "
    "the Backend Engineering Intern role.\n\nAt Acme Analytics I built reporting APIs with "
    "FastAPI and PostgreSQL that 3 teams used, and my Billing API project runs on the same "
    "stack with Redis for caching. That is close to the API work your post describes. Could we "
    "have a short call this week, or could you pass my resume on? It is attached."
)


def parts(body=GOOD_BODY, subject="Backend intern: FastAPI and PostgreSQL work",
          sign_off="Thanks,") -> dict:  # fmt: skip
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
    assert facts.lines[1] == "Education: B.Tech in Computer Science at IIIT Nagpur, graduating 2027"
    assert facts.lines[2] == "Skills that match this job: Python, FastAPI, PostgreSQL"
    # Billing API shares more of the post's skills than Heisenbug.
    assert facts.lines[3].startswith(
        'Project "Billing API": built with FastAPI, PostgreSQL, Redis.'
    )
    assert facts.lines[4].startswith("Work: Software Engineering Intern at Acme Analytics "
                                     "(May 2025 – Jul 2025)")  # fmt: skip
    assert "Heisenbug" not in "\n".join(facts.lines)  # only what fits this job
    assert "Recruiter name: Priya Raman" in facts.job_block


def test_signature_is_built_from_profile():
    assert signature(PERSON) == ("Ada Lovelace\n+91 98765 43210\nada.lovelace@example.com\n"
                                 "https://www.linkedin.com/in/ada-lovelace-dev · "
                                 "https://github.com/adalove")  # fmt: skip


# ------------------------------------------------------------------ pipeline


def test_two_stages_and_polished_version_wins(facts):
    polished = parts(subject="FastAPI and PostgreSQL intern for Nimbus Labs")
    llm = ScriptedLLM([parts(), polished])
    g = generate_email(llm, facts, "natural", PERSON.full_name)
    assert g.ok and g.rounds == 1 and g.llm_calls == 2
    assert g.subject == "FastAPI and PostgreSQL intern for Nimbus Labs"
    assert g.message.startswith("Hi Priya,\n\nI'm Ada") and g.message.endswith("\n\nThanks,")
    write, polish = llm.calls
    assert (write["v"], polish["v"]) == (WRITE_PROMPT, POLISH_PROMPT)
    assert "<facts>\n- Name: Ada Lovelace" in write["user"] and "<job>" in write["user"]
    assert "I hope this email finds you well" in write["system"]  # banned list is given
    assert write["system"].endswith("Natural: warm and conversational, plain everyday words, "
                                    "like a polite note to a person you respect.\n")  # fmt: skip
    assert '"subject":"Backend intern: FastAPI and PostgreSQL work"' in polish["user"]


def test_first_draft_kept_when_polish_breaks_a_rule(facts):
    bad = parts(body=GOOD_BODY.replace("Could we", "I hope this email finds you well. Could we"))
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
    assert failed == ["length"]  # the draft with the fewest problems is kept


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
