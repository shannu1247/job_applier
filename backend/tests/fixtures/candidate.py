"""A fictional candidate used by the cold email tests and the 20-post batch check."""

from datetime import date

from app.agents.cold_email import Person
from app.agents.matcher import Candidate, EducationFact, ExperienceFact, ProjectFact

PERSON = Person(
    full_name="Ada Lovelace",
    email="ada.lovelace@example.com",
    phone="+91 98765 43210",
    linkedin_url="https://www.linkedin.com/in/ada-lovelace-dev",
    github_url="https://github.com/adalove",
    institution="IIIT Nagpur",
    degree="B.Tech",
    field="Computer Science",
    graduation_year=2027,
)

CANDIDATE = Candidate(
    skills=[
        "Python",
        "FastAPI",
        "PostgreSQL",
        "Docker",
        "React",
        "TypeScript",
        "SQL",
        "Git",
        "pandas",
        "Redis",
        "LangGraph",
    ],  # fmt: skip
    projects=[
        ProjectFact(
            "Heisenbug",
            ["Python", "LangGraph", "Docker"],
            "An AI agent that reproduces bugs from issue reports and finds them in a "
            "repository. Cut manual triage time by about 40% on a test set of 50 issues.",
        ),
        ProjectFact(
            "Billing API",
            ["FastAPI", "PostgreSQL", "Redis"],
            "A REST API for clinic invoices with background jobs and caching.",
        ),
        ProjectFact(
            "Job Applier",
            ["React", "TypeScript", "FastAPI"],
            "A dashboard that tracks job applications and drafts emails.",
        ),
    ],
    experiences=[
        ExperienceFact(
            "Software Engineering Intern",
            "Acme Analytics",
            date(2025, 5, 1),
            date(2025, 7, 1),
            ["Python", "FastAPI", "PostgreSQL"],
            "Built internal reporting APIs used by 3 teams.",
        )
    ],
    educations=[EducationFact("B.Tech", "Computer Science", 2027)],
    location="Pune",
    graduation_year=2027,
)
