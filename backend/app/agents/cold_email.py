"""Cold Email agent: facts chosen by code, words written by the LLM, rules checked by code.

1. Select facts (code): your name and studies, the 2-3 best matched skills, the best
   project and the most relevant job, taken from the resume that will be attached
   (or your profile). This list is the ONLY thing the LLM may say about you.
2. Stage 1 (LLM): write subject, greeting, body and sign-off in the chosen style.
3. Stage 2 (LLM): rewrite for natural flow, same facts, told not to add any.
4. Checks (code, app/domain/email_rules.py): 60-120 words, subject <= 9 words, no banned
   phrases, no placeholders, every name/skill/number traceable to the facts or the post.
5. A failed check -> write again with the problems listed (max 3 rounds). Still failing ->
   the best draft is returned with its failed checks shown in red. Nothing is ever sent
   from here.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel

from app.agents.matcher import Candidate, uses_skills
from app.domain.email_rules import BANNED_PHRASES, Check, check_email
from app.domain.skills import canonical_skill
from app.llm.base import LLMProvider, load_prompt
from app.schemas.match import MatchResult

WRITE_PROMPT = "cold_email_write_v1"
POLISH_PROMPT = "cold_email_polish_v1"
MAX_ROUNDS = 3

STYLES: dict[str, str] = {
    "natural": "Natural: warm and conversational, plain everyday words, like a polite note "
    "to a person you respect.",
    "direct": "Direct: brief and to the point, short sentences, about 75 words in total; "
    "lead with the strongest fact.",
    "technical": "Technical: lead with the technical work; name the stack and what was "
    "built, concretely; written for an engineer or engineering manager.",
}


class EmailParts(BaseModel):
    subject: str
    greeting: str
    body: str
    sign_off: str


# ------------------------------------------------------------------ facts


@dataclass
class Person:
    """Profile details used for facts and the signature."""

    full_name: str
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None
    institution: str | None = None
    degree: str | None = None
    field: str | None = None
    graduation_year: int | None = None


@dataclass
class JobBrief:
    company: str
    title: str
    recruiter_name: str | None = None
    location: str | None = None
    responsibilities: list[str] = field(default_factory=list)
    summary: str | None = None
    required_skills: list[str] = field(default_factory=list)
    preferred_skills: list[str] = field(default_factory=list)
    description: str = ""  # full post text, for the fact check


@dataclass
class AllowedFacts:
    lines: list[str]
    job_block: str
    allowed_text: str
    allowed_skills: set[str]


def _first_sentence(text: str | None, limit: int = 200) -> str:
    if not text:
        return ""
    s = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
    return s[:limit].rstrip()


def _month(d: date | None) -> str:
    return d.strftime("%b %Y") if d else ""


def build_facts(
    person: Person,
    cand: Candidate,
    match: MatchResult,
    job: JobBrief,
    today: date,
    resume_attached: bool = True,
) -> AllowedFacts:
    lines = [f"Name: {person.full_name}"]
    if person.institution or person.degree:
        degree = " in ".join(x for x in (person.degree, person.field) if x) or "Studies"
        when = ""
        if person.graduation_year:
            verb = "graduating" if person.graduation_year >= today.year else "graduated"
            when = f", {verb} {person.graduation_year}"
        at = f" at {person.institution}" if person.institution else ""
        lines.append(f"Education: {degree}{at}{when}")

    shown = [e for e in match.skills if e.credit == 1]
    shown.sort(key=lambda e: not e.required)
    top_skills = [e.skill for e in shown[:3]]
    if top_skills:
        lines.append("Skills that match this job: " + ", ".join(top_skills))

    jd_canon = {canonical_skill(s) for s in job.required_skills + job.preferred_skills}
    best_proj = max(
        cand.projects,
        key=lambda p: len(uses_skills(p.tech_stack, f"{p.title} {p.text}".lower(), jd_canon)),
        default=None,
    )
    if best_proj and uses_skills(
        best_proj.tech_stack, f"{best_proj.title} {best_proj.text}".lower(), jd_canon
    ):
        stack = (
            f": built with {', '.join(best_proj.tech_stack[:4])}" if best_proj.tech_stack else ""
        )
        detail = _first_sentence(best_proj.text)
        lines.append(f'Project "{best_proj.title}"{stack}.' + (f" {detail}" if detail else ""))

    best_job = max(
        cand.experiences,
        key=lambda x: len(uses_skills(x.tech_stack, f"{x.role} {x.text}".lower(), jd_canon)),
        default=None,
    )
    if best_job:
        span = " – ".join(filter(None, [_month(best_job.start), _month(best_job.end) or "present"]))
        used = f", used {', '.join(best_job.tech_stack[:4])}" if best_job.tech_stack else ""
        detail = _first_sentence(best_job.text)
        lines.append(
            f"Work: {best_job.role} at {best_job.company} ({span}){used}."
            + (f" {detail}" if detail else "")
        )
    lines.append(
        "Resume: attached to the email"
        if resume_attached
        else "Resume: NOT attached (do not mention an attachment; offer to send it on request)"
    )

    job_lines = [
        f"Company: {job.company}",
        f"Role: {job.title}",
        f"Recruiter name: {job.recruiter_name or 'not given'}",
    ]
    if job.location:
        job_lines.append(f"Location: {job.location}")
    if job.responsibilities:
        job_lines.append("What the role involves: " + "; ".join(job.responsibilities[:3]))
    elif job.summary:
        job_lines.append(f"About the role: {job.summary}")
    if job.required_skills:
        job_lines.append("Skills the post asks for: " + ", ".join(job.required_skills[:8]))
    job_block = "\n".join(job_lines)

    allowed_skills = {canonical_skill(s) for s in top_skills} | jd_canon
    for p in cand.projects:
        allowed_skills |= {canonical_skill(s) for s in p.tech_stack}
    for x in cand.experiences:
        allowed_skills |= {canonical_skill(s) for s in x.tech_stack}
    allowed_text = "\n".join([*lines, job_block, job.description, person.full_name])
    return AllowedFacts(lines, job_block, allowed_text, allowed_skills)


def signature(person: Person) -> str:
    links = [u for u in (person.linkedin_url, person.github_url, person.portfolio_url) if u]
    rows = [person.full_name, *(x for x in (person.phone, person.email) if x)]
    if links:
        rows.append(" · ".join(links))
    return "\n".join(rows)


# ------------------------------------------------------------------ generation


def compose(parts: EmailParts) -> str:
    """The message the word rule counts: greeting + body + sign-off (no signature)."""
    body = re.sub(r"\n{3,}", "\n\n", parts.body.strip())
    return f"{parts.greeting.strip()}\n\n{body}\n\n{parts.sign_off.strip()}"


def _tidy(parts: EmailParts, name: str) -> EmailParts:
    sign_off = parts.sign_off.strip()
    # The signature carries the name; drop it if the model added it anyway.
    for piece in (name, name.split()[0] if name else ""):
        if piece and sign_off.endswith(piece):
            sign_off = sign_off[: -len(piece)].rstrip(" ,\n") + ","
    subject = re.sub(r"\s+", " ", parts.subject).strip().strip('"')
    return EmailParts(
        subject=subject, greeting=parts.greeting.strip(), body=parts.body.strip(), sign_off=sign_off
    )


@dataclass
class GeneratedEmail:
    subject: str
    message: str
    checks: list[Check]
    rounds: int
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    model: str

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)


def _prompt(name: str, style: str) -> str:
    banned = "\n".join(f"- {b}" for b in BANNED_PHRASES)
    return load_prompt(name).replace("{banned}", banned).replace("{style}", STYLES[style])


def generate_email(
    llm: LLMProvider, facts: AllowedFacts, style: str, person_name: str
) -> GeneratedEmail:
    if style not in STYLES:
        raise ValueError(f"unknown style {style}")
    base = "<facts>\n" + "\n".join(f"- {f}" for f in facts.lines) + "\n</facts>\n"
    base += f"<job>\n{facts.job_block}\n</job>"
    write_sys, polish_sys = _prompt(WRITE_PROMPT, style), _prompt(POLISH_PROMPT, style)

    best: GeneratedEmail | None = None
    calls = p_tok = c_tok = 0
    problems: list[str] = []
    model = llm.model
    for rnd in range(1, MAX_ROUNDS + 1):
        note = (
            "\n\nYour last draft failed these checks; fix them:\n- " + "\n- ".join(problems)
            if problems
            else ""
        )
        w = llm.complete_structured(
            system=write_sys, user=base + note, schema=EmailParts, prompt_version=WRITE_PROMPT
        )
        draft = _tidy(w.value, person_name)
        p = llm.complete_structured(
            system=polish_sys,
            user=f"{base}\n<draft>\n{draft.model_dump_json()}\n</draft>",
            schema=EmailParts,
            prompt_version=POLISH_PROMPT,
        )
        calls += 2
        p_tok += w.prompt_tokens + p.prompt_tokens
        c_tok += w.completion_tokens + p.completion_tokens
        model = p.model
        polished = _tidy(p.value, person_name)
        # Prefer the polished version; fall back to the first draft if polishing broke a rule.
        for parts in (polished, draft):
            message = compose(parts)
            checks = check_email(parts.subject, message, facts.allowed_text, facts.allowed_skills)
            current = GeneratedEmail(
                parts.subject, message, checks, rnd, calls, p_tok, c_tok, model
            )
            failed = sum(not c.ok for c in checks)
            if best is None or failed < sum(not c.ok for c in best.checks):
                best = current
            if current.ok:
                return current
        problems = [
            c.message
            for c in check_email(
                polished.subject, compose(polished), facts.allowed_text, facts.allowed_skills
            )
            if not c.ok
        ]
    assert best is not None
    best.rounds, best.llm_calls = MAX_ROUNDS, calls
    best.prompt_tokens, best.completion_tokens = p_tok, c_tok
    return best
