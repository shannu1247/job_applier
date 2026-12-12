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

WRITE_PROMPT = "cold_email_write_v2"
POLISH_PROMPT = "cold_email_polish_v2"
MAX_ROUNDS = 3

STYLES: dict[str, str] = {
    "natural": "Natural: formal but warm, plain everyday words, like a polite note to a "
    "person you respect.",
    "direct": "Direct: formal and brief, short sentences, about 80 words in total.",
    "technical": "Technical: formal; in paragraph 2 name the stack and what was built, "
    "concretely; written for an engineer or engineering manager.",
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


_DEGREE_YEARS = [  # course length, to say "3rd-year" / "final-year"
    (re.compile(r"\b(b\.?\s?tech|b\.?e\b|bachelor of (technology|engineering))", re.I), 4),
    (re.compile(r"\b(m\.?\s?tech|m\.?e\b|m\.?sc|mca|mba|master)", re.I), 2),
    (re.compile(r"\b(b\.?sc|bca|b\.?com|b\.?a\b|bachelor)", re.I), 3),
    (re.compile(r"\bdiploma\b", re.I), 3),
]
_ORDINAL = {1: "1st", 2: "2nd", 3: "3rd"}


def year_of_study(degree: str | None, graduation_year: int | None, today: date) -> str | None:
    """'final-year' / '3rd-year' from the degree and graduation year, or None if unsure.

    An academic year starts in July: in Dec 2026 a 4-year course ending in 2027 is in
    its final (4th) year.
    """
    if not degree or not graduation_year:
        return None
    length = next((n for rx, n in _DEGREE_YEARS if rx.search(degree)), None)
    if length is None:
        return None
    academic_end = today.year + (1 if today.month >= 7 else 0)
    current = length - (graduation_year - academic_end)
    if current == length:
        return "final-year"
    if 1 <= current < length:
        return f"{_ORDINAL.get(current, f'{current}th')}-year"
    return None


def _headline(x) -> str:
    stack = f" ({', '.join(x.tech_stack[:4])})" if x.tech_stack else ""
    return f"{x.role} at {x.company}{stack}"


def build_facts(
    person: Person,
    cand: Candidate,
    match: MatchResult,
    job: JobBrief,
    today: date,
    resume_attached: bool = True,
) -> AllowedFacts:
    """The only facts the writer may use, labelled by the paragraph they belong to."""
    lines = [f"Name: {person.full_name}"]
    if person.institution or person.degree:
        degree = " in ".join(x for x in (person.degree, person.field) if x) or "Studies"
        when = ""
        if person.graduation_year:
            verb = "graduating" if person.graduation_year >= today.year else "graduated"
            when = f", {verb} {person.graduation_year}"
        at = f" at {person.institution}" if person.institution else ""
        year = year_of_study(person.degree, person.graduation_year, today)
        lines.append(
            f"Studies (paragraph 1): {degree}{at}{when}" + (f"; {year} student" if year else "")
        )

    jd_canon = {canonical_skill(s) for s in job.required_skills + job.preferred_skills}

    def job_fit(x) -> int:
        return len(uses_skills(x.tech_stack, f"{x.role} {x.text}".lower(), jd_canon))

    def proj_fit(p) -> int:
        return len(uses_skills(p.tech_stack, f"{p.title} {p.text}".lower(), jd_canon))

    # Paragraph 1: experience in one breath - role, company, stack. Most recent first.
    recent = sorted(cand.experiences, key=lambda x: (x.end is None, x.end or x.start or date.min),
                    reverse=True)  # fmt: skip
    if recent:
        lines.append(
            "Experience, short (paragraph 1, role + company + stack only, no details): "
            + "; ".join(_headline(x) for x in recent[:2])
        )

    # Paragraph 2: what is relevant to this role.
    shown = [e for e in match.skills if e.credit == 1]
    shown.sort(key=lambda e: not e.required)
    top_skills = [e.skill for e in shown[:3]]
    if top_skills:
        lines.append("Relevant skills for this role (paragraph 2): " + ", ".join(top_skills))
    best_job = max(cand.experiences, key=job_fit, default=None)
    if best_job and job_fit(best_job):
        span = " – ".join(filter(None, [_month(best_job.start), _month(best_job.end) or "present"]))
        detail = _first_sentence(best_job.text)
        lines.append(
            f"Relevant work (paragraph 2): {best_job.role} at {best_job.company} ({span})."
            + (f" {detail}" if detail else "")
        )
    ranked = sorted(cand.projects, key=proj_fit, reverse=True)
    best_proj = ranked[0] if ranked and proj_fit(ranked[0]) else None
    if best_proj:
        stack = (
            f": built with {', '.join(best_proj.tech_stack[:4])}" if best_proj.tech_stack else ""
        )
        detail = _first_sentence(best_proj.text)
        lines.append(
            f'Relevant project (paragraph 2): "{best_proj.title}"{stack}.'
            + (f" {detail}" if detail else "")
        )

    # Paragraph 2, last line: other work beyond what this role asks for.
    others = [p for p in ranked if p is not best_proj][:2]
    if others:
        lines.append(
            "Other work, one short line (paragraph 2): "
            + "; ".join(
                f'"{p.title}"' + (f" ({', '.join(p.tech_stack[:3])})" if p.tech_stack else "")
                for p in others
            )
        )
    lines.append(
        "Resume (paragraph 3): attached to the email"
        if resume_attached
        else "Resume: NOT attached (do not mention an attachment)"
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
    """Name, phone and GitHub (your format). Edit it per draft if you want more."""
    rows = [person.full_name]
    if person.phone:
        rows.append(f"Phone: {person.phone}")
    if person.github_url:
        rows.append(f"GitHub: {person.github_url}")
    return "\n".join(rows)


def structure_check(message: str) -> Check:
    """Your layout: greeting, 3 paragraphs (who you are / relevant work / resume + thanks),
    sign-off. Used for generated drafts; your own edits are not forced into it."""
    blocks = [b for b in re.split(r"\n\s*\n", message.strip()) if b.strip()]
    paragraphs = len(blocks) - 2  # minus greeting and sign-off
    return Check(
        key="structure",
        ok=paragraphs == 3,
        message="3 paragraphs: who you are, relevant work, resume and thanks"
        if paragraphs == 3
        else f"Needs exactly 3 paragraphs (found {max(paragraphs, 0)})",
    )


_QUOTED = re.compile(r'"([^"]{2,80})"')
_AT_COMPANY = re.compile(r" at ([^;(]+?) \(")


def _project_titles(lines: list[str]) -> list[str]:
    return [t for ln in lines if ln.startswith(("Relevant project", "Other work"))
            for t in _QUOTED.findall(ln)]  # fmt: skip


def _companies(lines: list[str]) -> list[str]:
    return [c.strip() for ln in lines if ln.startswith("Experience, short")
            for c in _AT_COMPANY.findall(ln)]  # fmt: skip


def content_check(message: str, fact_lines: list[str]) -> Check:
    """Each project named once, and never placed inside a job ("during my internship I
    built <project>") unless a fact says so. Generated drafts only, like structure_check."""
    low = message.lower()
    titles = _project_titles(fact_lines)
    repeated = [t for t in titles if low.count(t.lower()) > 1]
    job_words = ["internship", "as an intern", *(c.lower() for c in _companies(fact_lines))]
    misplaced = []
    for sentence in re.split(r"(?<=[.!?])\s+", message):
        sl = sentence.lower()
        if any(w in sl for w in job_words):
            misplaced += [t for t in titles if t.lower() in sl]
    problems = []
    if repeated:
        problems.append("Name each project once: " + ", ".join(repeated))
    if misplaced:
        problems.append(
            "Projects are not part of the internship/job; mention them in their own "
            "sentence: " + ", ".join(dict.fromkeys(misplaced))
        )
    return Check(key="content", ok=not problems,
                 message="Each project named once and kept apart from jobs" if not problems
                 else "; ".join(problems))  # fmt: skip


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
            checks += [structure_check(message), content_check(message, facts.lines)]
            current = GeneratedEmail(
                parts.subject, message, checks, rnd, calls, p_tok, c_tok, model
            )
            failed = sum(not c.ok for c in checks)
            if best is None or failed < sum(not c.ok for c in best.checks):
                best = current
            if current.ok:
                return current
        polished_checks = check_email(
            polished.subject, compose(polished), facts.allowed_text, facts.allowed_skills
        )
        polished_checks += [
            structure_check(compose(polished)),
            content_check(compose(polished), facts.lines),
        ]
        problems = [c.message for c in polished_checks if not c.ok]
    assert best is not None
    best.rounds, best.llm_calls = MAX_ROUNDS, calls
    best.prompt_tokens, best.completion_tokens = p_tok, c_tok
    return best
