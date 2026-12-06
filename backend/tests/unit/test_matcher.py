"""Matcher: deterministic scores with hand-checked expected values."""

from datetime import date

import pytest

from app.agents.matcher import (
    Candidate,
    EducationFact,
    ExperienceFact,
    JobFacts,
    ProjectFact,
    degree_level,
    experience_months,
    score_match,
)
from app.domain.skills import canonical_skill, mentioned_in

TODAY = date(2026, 12, 6)


def comp(result, key):
    return next(c for c in result.components if c.key == key)


def ev(result, skill):
    return next(e for e in result.skills if e.skill == skill)


@pytest.fixture
def backend_job():
    return JobFacts(
        required_skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
        preferred_skills=["Redis", "Kubernetes"],
        min_years=1,
        education_req="B.Tech in Computer Science or related",
        job_type="internship",
        work_mode="onsite",
        location="Pune, India",
    )


@pytest.fixture
def ada():
    return Candidate(
        skills=["Python", "FastAPI", "Docker"],
        projects=[ProjectFact("Billing API", ["FastAPI", "PostgreSQL", "Redis"], "Invoices")],
        experiences=[
            ExperienceFact("Intern", "Acme", date(2025, 5, 1), date(2025, 10, 1), ["Python"])
        ],
        educations=[EducationFact("B.Tech", "Computer Science", 2027)],
        location="Pune",
        graduation_year=2027,
    )


def test_known_score_with_every_part(ada, backend_job):
    r = score_match(ada, backend_job, TODAY)
    # 40 (4/4 required) + 5 (1/2 nice-to-have) + 10 (6 of 12 months) + 15 (project hits 4 >= 3)
    # + 10 (degree and field fit) + 5 (same city, still studying) = 85
    assert [(c.key, c.points) for c in r.components] == [
        ("required_skills", 40.0), ("preferred_skills", 5.0), ("experience", 10.0),
        ("projects", 15.0), ("education", 10.0), ("qualifications", 5.0),
    ]  # fmt: skip
    assert r.score == 85
    assert r.missing_skills == []
    assert r.matched_skills == ["Python", "FastAPI", "PostgreSQL", "Docker", "Redis"]
    assert ev(r, "PostgreSQL").source == 'project "Billing API"'
    assert ev(r, "Kubernetes").how == "missing"
    assert "6 months" in comp(r, "experience").reason
    assert comp(r, "projects").reason.startswith('Best project "Billing API" uses')
    assert any('Lead with your project "Billing API"' in s for s in r.suggestions)


def test_parts_not_asked_for_are_left_out_and_rest_rescaled():
    job = JobFacts(required_skills=["Go", "gRPC"])
    r = score_match(Candidate(skills=["golang"]), job, TODAY)
    # Only required skills (40) and projects (15) apply: 0.5 * 40/55 * 100 = 36.4 -> 36
    assert r.score == 36
    assert comp(r, "required_skills").max_points == pytest.approx(72.7)
    assert not comp(r, "experience").applicable and comp(r, "experience").max_points == 0
    assert comp(r, "projects").reason == "No projects found."
    assert r.missing_skills == ["gRPC"]


def test_nothing_to_compare_gives_zero_with_note():
    r = score_match(Candidate(skills=["Python"]), JobFacts(), TODAY)
    assert r.score == 0 and r.note == "The post has too few details to score."


def test_rough_score_note_when_few_requirements():
    r = score_match(Candidate(), JobFacts(min_years=0), TODAY)
    assert r.score == 100 and "rough" in r.note  # only experience (20) applies


# ------------------------------------------------------------------ skill evidence


def test_evidence_kinds_and_credit():
    c = Candidate(
        skills=["TypeScript", "Postgres", "Firebase"],
        projects=[ProjectFact("Shop", [], "Built RESTful APIs for a small shop.")],
    )
    job = JobFacts(required_skills=["JavaScript", "SQL", "MongoDB", "REST APIs", "Java"])
    r = score_match(c, job, TODAY)
    assert (ev(r, "JavaScript").how, ev(r, "JavaScript").source) == ("implied", "via TypeScript")
    assert ev(r, "SQL").source == "via Postgres"
    assert (ev(r, "MongoDB").credit, ev(r, "MongoDB").source) == (0.5, "related: Firebase")
    assert (ev(r, "REST APIs").how, ev(r, "REST APIs").source) == (
        "text",
        'named in project "Shop"',
    )
    assert ev(r, "Java").credit == 0  # TypeScript/JavaScript never count as Java
    # 3.5 of 5 required -> 0.7; projects: Shop shows REST APIs only -> 1/3
    assert comp(r, "required_skills").value == 0.7
    assert comp(r, "projects").value == pytest.approx(1 / 3, abs=1e-3)
    assert any("close to" in s and "MongoDB" in s for s in r.suggestions)


def test_required_skill_is_not_counted_twice_as_preferred():
    job = JobFacts(required_skills=["Postgres"], preferred_skills=["PostgreSQL", "Redis"])
    r = score_match(Candidate(skills=["PostgreSQL"]), job, TODAY)
    assert [e.skill for e in r.skills] == ["Postgres", "Redis"]


@pytest.mark.parametrize(
    "skill, text, found",
    [
        ("java", "wrote javascript daily", False),
        ("javascript", "wrote JavaScript daily".lower(), True),
        ("c++", "optimised c++ code", True),
        ("go", "go to market with go", False),  # too short to trust in free text
        ("kubernetes", "deployed on k8s", True),  # alias spelling
        ("rest api", "built restful apis", True),
        ("react", "used reactive streams", False),
    ],
)
def test_skill_mentions_in_text(skill, text, found):
    assert mentioned_in(canonical_skill(skill), text) is found


def test_resume_suggestion_points_to_profile_skill():
    c = Candidate(skills=["Python"], profile_skills={"python", "docker"})
    r = score_match(c, JobFacts(required_skills=["Python", "Docker", "Rust"]), TODAY)
    assert r.suggestions[0].startswith('"Docker" is in your profile but not in this resume')
    assert r.suggestions[1].startswith('The post asks for "Rust"')


# ------------------------------------------------------------------ experience


def test_overlapping_and_current_jobs():
    c = Candidate(experiences=[
        ExperienceFact("Dev", "A", date(2025, 1, 1), date(2025, 6, 1), ["Python"]),
        ExperienceFact("Dev", "B", date(2025, 4, 1), date(2025, 9, 1), ["Python"]),
        ExperienceFact("Support", "C", date(2026, 6, 1), None, [], "Helped customers"),
        ExperienceFact("No dates", "D"),
    ])  # fmt: skip
    rel, total = experience_months(c, {"python"}, TODAY)
    assert (rel, total) == (9, 16)  # Jan-Sep 2025 once; Jun-Dec 2026 is not Python work
    r = score_match(c, JobFacts(required_skills=["Python"], min_years=2), TODAY)
    # effective = 9 + 0.5 * 7 = 12.5 months of 24 needed
    assert comp(r, "experience").value == pytest.approx(12.5 / 24, abs=1e-3)
    assert any("2+ years" in s for s in r.suggestions)


def test_zero_years_needed():
    r = score_match(Candidate(), JobFacts(required_skills=["Go"], min_years=0), TODAY)
    assert comp(r, "experience").value == 1.0


# ------------------------------------------------------------------ education


@pytest.mark.parametrize(
    "text, level",
    [
        ("Master's degree in CS", 3),
        ("Bachelor's or Master's", 2),
        ("B.E./B.Tech", 2),
        ("M.Tech", 3),
        ("PhD in Machine Learning", 4),
        ("Any graduate", 2),
        ("Diploma in IT", 1),
        ("Good communication", None),
    ],
)
def test_degree_levels(text, level):
    assert degree_level(text) == level


@pytest.mark.parametrize(
    "req, degree, field, value",
    [
        ("Bachelor's in Computer Science", "B.Tech", "Computer Science", 1.0),
        ("Master's in Computer Science", "B.Tech", "Computer Science", 0.4),
        ("Master's in CS or equivalent experience", "B.Tech", "CSE", 0.7),
        ("B.Tech in CS or related field", "B.Tech", "Electronics", 0.8),
        ("Degree in Statistics", "B.A.", "History", 0.5),
    ],
)
def test_education_fit(req, degree, field, value):
    c = Candidate(educations=[EducationFact(degree, field, 2025)])
    r = score_match(c, JobFacts(education_req=req), TODAY)
    assert comp(r, "education").value == pytest.approx(value)


def test_no_education_scores_zero_and_suggests_adding_it():
    r = score_match(Candidate(), JobFacts(education_req="Bachelor's degree"), TODAY)
    assert comp(r, "education").value == 0
    assert "Add your education to your profile so it can be compared." in r.suggestions


# ------------------------------------------------------------------ location and stage


def test_remote_role_and_graduated_intern():
    c = Candidate(location="Chennai", graduation_year=2025)
    r = score_match(c, JobFacts(work_mode="remote", job_type="internship"), TODAY)
    assert comp(r, "qualifications").value == 0.75  # remote 1 + graduated intern 0.5


def test_other_city_and_too_early_for_full_time():
    c = Candidate(location="Chennai, India", graduation_year=2029)
    job = JobFacts(location="Pune", job_type="full_time")
    r = score_match(c, job, TODAY)
    q = comp(r, "qualifications")
    assert q.value == 0 and q.reason.startswith("The role is in Pune, you are in Chennai")
    assert any("relocate" in s for s in r.suggestions)
