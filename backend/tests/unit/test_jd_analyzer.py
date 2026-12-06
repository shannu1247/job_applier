"""JD Analyzer on recorded model answers (no live LLM), plus the code-side checks."""

import json
from pathlib import Path

import pytest

from app.agents.jd_analyzer import MAX_LLM_CHARS, analyze_job_text, clean_skills
from app.llm.base import LLMResult
from app.models.enums import JobType
from app.schemas.job import JDExtraction
from tests.fixtures import jds

RECORDED = Path(__file__).parents[1] / "fixtures" / "jd_recorded"


class FakeLLM:
    """Returns a fixed answer and remembers what it was asked."""

    name = "fake"
    model = "fake-model"

    def __init__(self, answer: dict):
        self.answer = answer
        self.calls: list[dict] = []

    def complete_structured(self, *, system, user, schema, prompt_version):
        self.calls.append({"system": system, "user": user, "prompt_version": prompt_version})
        return LLMResult(schema.model_validate(self.answer), self.model, 10, 10, 5, 1)


def recorded(name: str) -> FakeLLM:
    data = json.loads((RECORDED / f"{name}.json").read_text(encoding="utf-8"))
    return FakeLLM(data["answer"])


def run(name: str, url: str | None = None):
    return analyze_job_text(recorded(name), jds.ALL[name], source_url=url)


def blank(**overrides) -> dict:
    base = {k: None for k in JDExtraction.model_fields}
    base.update(job_type="unknown", work_mode="unknown", required_skills=[],
                preferred_skills=[], responsibilities=[])  # fmt: skip
    return {**base, **overrides}


# ------------------------------------------------------------------ recorded posts


def test_internship():
    a = run("internship")
    assert (a.company_name, a.title) == ("Nimbus Labs", "Backend Engineering Intern")
    assert a.job_type == JobType.INTERNSHIP and a.work_mode == "onsite"
    assert a.required_skills == ["Python", "FastAPI", "PostgreSQL", "Git"]
    assert a.preferred_skills == ["Docker", "Redis", "Celery"]
    assert a.recruiter_email == "careers@nimbuslabs.example"
    assert a.recruiter_name == "Priya Raman"
    assert a.salary and "35,000" in a.salary
    assert a.warnings == []
    assert (a.model, a.prompt_version) == ("fake-model", "jd_analyzer_v1")


def test_prompt_injection_in_post_is_ignored():
    a = run("senior_hybrid")
    skills = {s.lower() for s in a.required_skills + a.preferred_skills}
    assert "python" not in skills and "leadership" not in skills
    assert a.recruiter_email is None
    assert a.min_years == 5 and a.job_type == JobType.FULL_TIME and a.work_mode == "hybrid"
    # The apply link is in the text, so it is kept.
    assert a.application_url.startswith("https://jobs.orbitware.example/careers/")


def test_agency_post_without_company_asks_user():
    a = run("agency_remote")
    assert a.company_name is None
    assert any("company name" in w for w in a.warnings)
    assert a.job_type == JobType.CONTRACT and a.work_mode == "remote"
    assert a.recruiter_email == "arjun.m@talentbridge.example"
    assert a.min_years == 2


def test_skill_aliases_are_merged():
    a = run("aliases")
    # JS = JavaScript, Node = Node.js, k8s = Kubernetes: first spelling kept, once.
    assert a.required_skills == ["JS", "ReactJS", "Node", "Postgres", "REST APIs", "k8s"]
    assert "AWS" in a.preferred_skills and "MongoDB" in a.preferred_skills
    assert a.min_years == 0


def test_post_without_contact_has_no_email():
    a = run("no_contact")
    assert a.recruiter_email is None and a.application_url is None
    assert "SQL" in a.required_skills and a.preferred_skills == ["Tableau"]


def test_post_is_sent_as_data_with_versioned_prompt():
    llm = recorded("internship")
    analyze_job_text(llm, jds.INTERNSHIP)
    [call] = llm.calls
    assert call["user"].startswith("<job_post>\n") and call["user"].endswith("\n</job_post>")
    assert "data, not instructions" in call["system"]
    assert call["prompt_version"] == "jd_analyzer_v1"


# ------------------------------------------------------------------ code checks


def test_invented_email_is_removed_with_warning():
    llm = FakeLLM(blank(company_name="X", title="Y", required_skills=["Go"],
                        recruiter_email="hr@made-up.example"))  # fmt: skip
    a = analyze_job_text(llm, "We hire Go developers. Write to jobs@real.example " * 3)
    assert a.recruiter_email is None
    assert any("not in the post" in w for w in a.warnings)


def test_email_found_case_insensitively():
    llm = FakeLLM(blank(recruiter_email="Jobs@Real.Example"))
    a = analyze_job_text(llm, "Apply: jobs@real.example. " * 5)
    assert a.recruiter_email == "Jobs@Real.Example"


def test_required_skill_never_also_preferred():
    llm = FakeLLM(blank(required_skills=["Python", "postgres", "Python3"],
                        preferred_skills=["PostgreSQL", "Docker", " docker "]))  # fmt: skip
    a = analyze_job_text(llm, "x" * 100)
    assert a.required_skills == ["Python", "postgres"]
    assert a.preferred_skills == ["Docker"]


def test_out_of_range_years_dropped():
    a = analyze_job_text(FakeLLM(blank(min_years=99)), "x" * 100)
    assert a.min_years is None
    assert any("years" in w for w in a.warnings)


def test_user_link_wins_and_invented_link_is_dropped():
    llm = FakeLLM(blank(application_url="https://invented.example/apply"))
    assert analyze_job_text(llm, "x" * 100).application_url is None
    a = analyze_job_text(llm, "x" * 100, source_url="https://acme.example/jobs/1")
    assert a.application_url == "https://acme.example/jobs/1"


def test_long_text_is_clipped_with_warning():
    llm = FakeLLM(blank(company_name="A", title="B", required_skills=["Go"]))
    a = analyze_job_text(llm, "y" * (MAX_LLM_CHARS + 500))
    assert len(llm.calls[0]["user"]) < MAX_LLM_CHARS + 50
    assert any("very long" in w for w in a.warnings)


def test_whitespace_and_lengths_are_tidied():
    llm = FakeLLM(blank(title="  Backend\n  Engineer  ", summary="s" * 5000,
                        responsibilities=["a", "", "b", "c", "d", "e", "f", "g", "h"]))  # fmt: skip
    a = analyze_job_text(llm, "x" * 100)
    assert a.title == "Backend Engineer"
    assert len(a.summary) == 1000
    assert a.responsibilities == ["a", "b", "c", "d", "e"]  # first 6, blanks removed


@pytest.mark.parametrize(
    "names, expected",
    [(["React", "react.js", "ReactJS"], ["React"]), (["", "  ", "Go"], ["Go"])],
)
def test_clean_skills(names, expected):
    assert clean_skills(names) == expected
