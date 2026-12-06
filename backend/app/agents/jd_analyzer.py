"""JD Analyzer agent: job post text -> checked `JobAnalysis`.

The LLM only extracts. Code then cleans and checks its answer:
- skills are de-duplicated through the alias table ("JS" and "JavaScript" are one),
  and a skill that is required is never also listed as preferred;
- a recruiter email or apply link is kept only if it is really in the text
  (the model must never invent contact details);
- numbers and text lengths are kept in range.
Anything removed or missing is reported in `warnings`, so the user sees it.
"""

import re
from collections.abc import Iterable

from email_validator import EmailNotValidError, validate_email

from app.domain.skills import canonical_skill
from app.llm.base import LLMProvider, load_prompt
from app.schemas.job import JDExtraction, JobAnalysis

PROMPT_VERSION = "jd_analyzer_v1"
# The useful part of a posting fits easily; longer text is mostly boilerplate.
MAX_LLM_CHARS = 24_000
MAX_SKILLS = 40

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")


def analyze_job_text(llm: LLMProvider, text: str, source_url: str | None = None) -> JobAnalysis:
    clipped = text[:MAX_LLM_CHARS]
    result = llm.complete_structured(
        system=load_prompt(PROMPT_VERSION),
        user=f"<job_post>\n{clipped}\n</job_post>",
        schema=JDExtraction,
        prompt_version=PROMPT_VERSION,
    )
    analysis = clean_extraction(result.value, text, source_url)
    if len(text) > MAX_LLM_CHARS:
        analysis.warnings.append(
            "The post is very long; only the first part was read. Check the skills."
        )
    analysis.model = result.model
    analysis.prompt_version = PROMPT_VERSION
    return analysis


# ------------------------------------------------------------------ clean-up


def _text(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    value = re.sub(r"\s+", " ", value).strip().strip(",;")
    return value[:limit].rstrip() or None


def clean_skills(names: Iterable[str], exclude: Iterable[str] = ()) -> list[str]:
    """De-duplicate by canonical name, keeping the first spelling seen."""
    seen = {canonical_skill(n) for n in exclude}
    out: list[str] = []
    for raw in names:
        name = _text(raw, 100)
        if not name:
            continue
        key = canonical_skill(name)
        if key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out[:MAX_SKILLS]


def _email_in_text(email: str | None, text: str) -> tuple[str | None, str | None]:
    """Return (email, warning). The email must appear in the text and be valid."""
    if not email:
        return None, None
    email = email.strip().strip("<>.,;:")
    found = {e.lower().rstrip(".") for e in _EMAIL_RE.findall(text)}
    if email.lower() not in found:
        return None, "A contact email was suggested that is not in the post, so it was removed."
    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        return None, "The contact email in the post does not look valid, so it was left out."
    return email, None


def _url_in_text(url: str | None, text: str) -> str | None:
    if not url:
        return None
    url = url.strip().rstrip(".,;")
    links = {u.rstrip(".,;") for u in _URL_RE.findall(text)}
    return url if url in links and len(url) <= 2000 else None


def clean_extraction(x: JDExtraction, text: str, source_url: str | None) -> JobAnalysis:
    warnings: list[str] = []
    required = clean_skills(x.required_skills)
    preferred = clean_skills(x.preferred_skills, exclude=required)

    email, email_warning = _email_in_text(x.recruiter_email, text)
    if email_warning:
        warnings.append(email_warning)

    min_years = x.min_years
    if min_years is not None and not 0 <= min_years <= 50:
        min_years = None
        warnings.append("The years of experience looked wrong, so they were left out.")

    analysis = JobAnalysis(
        company_name=_text(x.company_name, 200),
        title=_text(x.title, 200),
        job_type=x.job_type,
        work_mode=x.work_mode,
        location=_text(x.location, 200),
        required_skills=required,
        preferred_skills=preferred,
        min_years=min_years,
        education_req=_text(x.education_req, 300),
        responsibilities=[r for r in (_text(s, 300) for s in x.responsibilities[:6]) if r],
        recruiter_name=_text(x.recruiter_name, 200),
        recruiter_email=email,
        # A link the user gave wins; otherwise only a link copied from the text.
        application_url=source_url or _url_in_text(x.application_url, text),
        salary=_text(x.salary, 200),
        summary=_text(x.summary, 1000),
        warnings=warnings,
    )
    if not analysis.company_name:
        analysis.warnings.append("No company name was found. Please fill it in.")
    if not analysis.title:
        analysis.warnings.append("No job title was found. Please fill it in.")
    if not required and not preferred:
        analysis.warnings.append("No technical skills were found. Add them if the post has any.")
    return analysis
