"""Resume reading on three different real-world layouts (built in tests/fixtures)."""

from datetime import date

import pytest

from app.domain.pdf_lines import Line, clean_text
from app.domain.resume_parser import find_dates, parse_resume, split_entries
from app.schemas.resume import ResumeExtraction
from app.services.resumes import read_pdf
from tests.fixtures import resumes as fx


@pytest.fixture(scope="module")
def classic():
    return read_pdf(fx.classic())["extraction"]


@pytest.fixture(scope="module")
def plain():
    return read_pdf(fx.plain())["extraction"]


@pytest.fixture(scope="module")
def twoline():
    return read_pdf(fx.twoline())["extraction"]


def names(items, key="name"):
    return [i[key] for i in items]


# ------------------------------------------------------------- classic (LaTeX-like)


def test_classic_contact_details(classic):
    p = classic["personal"]
    assert p["full_name"] == "Ada Lovelace"  # ALL CAPS name is title-cased
    assert p["email"] == "ada.lovelace@example.com"
    assert p["phone"] == "+91 98765 43210"
    # Links hidden behind the words "GitHub"/"LinkedIn" are found; repo link -> profile.
    assert p["github_url"] == "https://github.com/adalove"
    assert p["linkedin_url"] == "https://www.linkedin.com/in/ada-lovelace-dev"
    assert p["portfolio_url"] is None  # nothing taken from inside the email address


def test_classic_skills_keep_their_category(classic):
    by_name = {s["name"]: s["category"] for s in classic["skills"]}
    assert by_name["C++"] == "language"
    assert by_name["FastAPI"] == "framework"
    assert by_name["Docker"] == "tool"
    # Tech used in projects/experience is added once, without duplicates.
    assert "LangGraph" in by_name and "TypeScript" in by_name
    assert names(classic["skills"]).count("Python") == 1


def test_classic_projects_and_wrapped_bullets(classic):
    heis, applier = classic["projects"]
    assert heis["title"] == "Heisenbug"
    assert heis["tech_stack"] == ["Python", "LangGraph", "Docker"]
    # A bullet that wrapped onto two lines stays one highlight.
    assert heis["highlights"][0].endswith("finds in a repository.")
    assert len(heis["highlights"]) == 2
    assert applier["title"] == "Job Applier" and applier["tech_stack"] == ["React", "TypeScript"]


def test_classic_experience(classic):
    [x] = classic["experiences"]
    assert x["role"] == "Software Engineering Intern"
    assert x["company"] == "Acme Analytics" and x["location"] == "Bengaluru"
    assert x["kind"] == "internship"
    assert (x["start_date"], x["end_date"]) == ("2025-05-01", "2025-07-01")
    assert x["tech_stack"] == ["Python", "FastAPI", "PostgreSQL"]
    assert "Tech Stack" not in (x["description"] or "")


def test_classic_education_and_achievements(classic):
    [e] = classic["educations"]
    assert e["institution"] == "Indian Institute of Information Technology, Nagpur"
    assert e["degree"] == "B.Tech"
    assert e["field"] == "Electronics and Communication Engineering"
    assert (e["start_year"], e["end_year"], e["grade"]) == (2023, 2027, "8.62/10")
    titles = names(classic["achievements"], "title")
    # A bare year is not turned into a made-up 1 January date.
    assert titles[0] == "Winner, Smart India Hackathon 2024 (team of 6)"
    assert classic["achievements"][0]["achieved_on"] is None


# ------------------------------------------------------------- plain (no bold at all)


def test_plain_contact_and_text_urls(plain):
    p = plain["personal"]
    assert p["full_name"] == "Bob Builder"
    assert p["phone"] == "+1 (415) 555-0134"
    assert p["github_url"] == "https://github.com/bobbuilds"
    assert p["linkedin_url"] == "https://www.linkedin.com/in/bob-b"
    assert p["portfolio_url"] == "https://bobbuilds.dev"  # leetcode is not a portfolio
    assert p["summary"] == "Backend developer who enjoys making slow systems fast."


def test_plain_sections_with_other_heading_names(plain):
    assert set(plain["sections_found"]) >= {"summary", "experience", "projects", "education",
                                            "skills", "achievements"}  # fmt: skip
    [x] = plain["experiences"]
    assert (x["role"], x["company"], x["location"]) == (
        "Backend Developer Intern",
        "Globex",
        "Pune",
    )
    assert x["description"].count("\n") == 1  # two bullet points
    [proj] = plain["projects"]
    assert proj["title"] == "Chat Server"
    assert proj["tech_stack"] == ["Node.js", "Redis", "WebSockets"]


def test_plain_education_degree_first(plain):
    be, school = plain["educations"]
    assert be["institution"] == "Pune Institute of Computer Technology"
    assert (be["degree"], be["field"], be["grade"]) == ("B.E.", "Computer Science", "8.1/10")
    assert (be["start_year"], be["end_year"]) == (2020, 2024)
    assert school["degree"] == "Class XII" and school["grade"] == "92%"
    assert school["institution"] == "Delhi Public School, Pune"


def test_plain_skills_and_certification(plain):
    python = next(s for s in plain["skills"] if s["name"] == "Python")
    assert python["proficiency"] == "Advanced"
    [cert] = plain["achievements"]
    assert cert == {"title": "AWS Certified Cloud Practitioner", "description": None,
                    "achieved_on": "2023-03-01"}  # fmt: skip


# ------------------------------------------------------------- twoline


def test_twoline_company_and_role_on_separate_lines(twoline):
    initech, hooli = twoline["experiences"]
    assert (initech["company"], initech["role"]) == ("Initech Labs", "Machine Learning Intern")
    assert initech["start_date"] == "2024-01-01" and initech["end_date"] == "2024-04-01"
    assert (hooli["company"], hooli["role"], hooli["kind"]) == (
        "Hooli",
        "Research Assistant",
        "job",
    )


def test_twoline_rest(twoline):
    assert twoline["personal"]["portfolio_url"] is None
    assert twoline["personal"]["phone"] is None  # not invented
    [e] = twoline["educations"]
    assert e["institution"] == "National Institute of Technology, Warangal"
    assert (e["degree"], e["field"], e["grade"]) == ("M.Tech", "Computer Science", "9.1")
    assert names(twoline["skills"]) == ["PyTorch", "scikit-learn", "Pandas", "Git", "Linux"]
    assert twoline["projects"] == []
    assert names(twoline["achievements"], "title") == [
        "Best Paper Award, IEEE Student Conference 2024", "Dean's List 2023",
    ]  # fmt: skip


@pytest.mark.parametrize("name", ["classic", "plain", "twoline"])
def test_every_sample_fits_the_api_schema(name):
    data = read_pdf(getattr(fx, name)())
    ResumeExtraction.model_validate(data["extraction"])
    assert len(data["text"]) > 200


# ------------------------------------------------------------- bad files and helpers


def test_scanned_and_encrypted_pdfs_report_a_clear_reason():
    assert "scanned image" in read_pdf(fx.scanned())["error"]
    assert "password" in read_pdf(fx.encrypted())["error"]
    assert "not a PDF" in read_pdf(b"hello")["error"]
    assert "damaged" in read_pdf(b"%PDF-1.7 garbage")["error"]


def test_no_headings_gives_a_warning_not_a_crash():
    out = parse_resume([Line("Just One Person"), Line("someone@example.com")])
    assert out["personal"]["email"] == "someone@example.com"
    assert out["warnings"] and out["projects"] == []


def test_date_ranges():
    r, rest = find_dates("Intern | Acme  Jan 2024 – Present")
    assert (r.start, r.end, r.ongoing, rest) == (date(2024, 1, 1), None, True, "Intern | Acme")
    r, _ = find_dates("06/2023 - 12/2023")
    assert (r.start, r.end) == (date(2023, 6, 1), date(2023, 12, 1))
    r, _ = find_dates("2020 to 2024")
    assert (r.start, r.end) == (date(2020, 1, 1), date(2024, 12, 1))
    assert find_dates("no dates here")[0].found is False


def test_ligatures_are_unpacked():
    assert clean_text("eﬃcient  ﬁx it") == "efficient fix it"


def test_entries_without_bold_split_after_bullets():
    lines = [Line("Proj A"), Line("- did x", x0=50), Line("Proj B"), Line("- did y", x0=50)]
    entries = split_entries(lines)
    assert [e.header_text for e in entries] == ["Proj A", "Proj B"]
