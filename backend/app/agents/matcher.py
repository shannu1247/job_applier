"""Job Matcher: explainable 0-100 score from code only (no LLM, no cost).

    score = 40 required skills + 10 nice-to-have skills + 20 experience
          + 15 projects + 10 education + 5 qualification checks

A part the post does not ask for (e.g. no years stated) is left out and the
other weights are scaled up, so a missing requirement never counts against you.
Every part comes with a plain reason, and every skill with its evidence.

Skill evidence, strongest first:
  in the skills list / a project or job tech stack  -> full credit
  named in project, job or resume text              -> full credit
  implied by another skill (FastAPI -> Python)      -> full credit, "via FastAPI"
  only a related skill (MySQL for PostgreSQL)       -> half credit
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from app.domain.skills import IMPLIES, RELATED, canonical_skill, mentioned_in
from app.schemas.match import MatchResult, ScoreComponent, SkillEvidence

SCORER_VERSION = "match-1"

WEIGHTS = {
    "required_skills": 40,
    "preferred_skills": 10,
    "experience": 20,
    "projects": 15,
    "education": 10,
    "qualifications": 5,
}
LABELS = {
    "required_skills": "Required skills",
    "preferred_skills": "Nice-to-have skills",
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
    "qualifications": "Location and career stage",
}
PROJECT_TARGET = 3  # a project using 3 of the post's skills earns full marks


# ------------------------------------------------------------------ inputs


@dataclass
class ProjectFact:
    title: str
    tech_stack: list[str] = field(default_factory=list)
    text: str = ""


@dataclass
class ExperienceFact:
    role: str
    company: str
    start: date | None = None
    end: date | None = None  # None = still there
    tech_stack: list[str] = field(default_factory=list)
    text: str = ""


@dataclass
class EducationFact:
    degree: str | None = None
    field: str | None = None
    end_year: int | None = None


@dataclass
class Candidate:
    skills: list[str] = field(default_factory=list)
    projects: list[ProjectFact] = field(default_factory=list)
    experiences: list[ExperienceFact] = field(default_factory=list)
    educations: list[EducationFact] = field(default_factory=list)
    text: str = ""  # free text: full resume text, or the profile summary
    location: str | None = None
    graduation_year: int | None = None
    # For a resume: skills in the full profile, to suggest "add it to this resume".
    profile_skills: set[str] | None = None


@dataclass
class JobFacts:
    required_skills: list[str] = field(default_factory=list)
    preferred_skills: list[str] = field(default_factory=list)
    min_years: float | None = None
    education_req: str | None = None
    job_type: str = "unknown"
    work_mode: str = "unknown"
    location: str | None = None


# ------------------------------------------------------------------ skill evidence


class _SkillIndex:
    """Where each of the candidate's skills is shown, by canonical name."""

    def __init__(self, c: Candidate) -> None:
        self.direct: dict[str, tuple[str, str | None, str]] = {}  # canon -> (how, source, name)
        for s in c.skills:
            self.direct.setdefault(canonical_skill(s), ("skill", "skills list", s))
        for p in c.projects:
            for s in p.tech_stack:
                self.direct.setdefault(canonical_skill(s), ("project", f'project "{p.title}"', s))
        for x in c.experiences:
            for s in x.tech_stack:
                self.direct.setdefault(canonical_skill(s), ("experience", _job_name(x), s))
        self.texts: list[tuple[str, str]] = [
            (f'project "{p.title}"', _lower(p.title, p.text)) for p in c.projects
        ]
        self.texts += [(_job_name(x), _lower(x.role, x.text)) for x in c.experiences]
        if c.text:
            self.texts.append(("resume text", c.text.lower()))

    def evidence(self, skill: str, required: bool) -> SkillEvidence:
        canon = canonical_skill(skill)
        if canon in self.direct:
            how, source, _ = self.direct[canon]
            return SkillEvidence(skill=skill, required=required, credit=1, how=how, source=source)  # type: ignore[arg-type]
        for source, text in self.texts:
            if mentioned_in(canon, text):
                return SkillEvidence(
                    skill=skill,
                    required=required,
                    credit=1,
                    how="text",
                    source=f"named in {source}",
                )
        for have, (_, _, name) in self.direct.items():
            if canon in IMPLIES.get(have, ()):
                return SkillEvidence(
                    skill=skill, required=required, credit=1, how="implied", source=f"via {name}"
                )
        for have, (_, _, name) in self.direct.items():
            if have in RELATED.get(canon, ()):
                return SkillEvidence(
                    skill=skill,
                    required=required,
                    credit=0.5,
                    how="related",
                    source=f"related: {name}",
                )
        return SkillEvidence(skill=skill, required=required, credit=0, how="missing")


def _job_name(x: ExperienceFact) -> str:
    if x.role and x.company:
        return f"{x.role} at {x.company}"
    return x.role or x.company or "experience"


def _lower(*parts: str | None) -> str:
    return " ".join(p for p in parts if p).lower()


def _uses_any(tech: Iterable[str], text: str, jd_canon: set[str]) -> list[str]:
    """JD skills (canonical) shown by one project or job: stack, implied, or named in its text."""
    stack = {canonical_skill(t) for t in tech}
    implied = set().union(*(IMPLIES.get(s, set()) for s in stack)) if stack else set()
    return sorted(c for c in jd_canon if c in stack or c in implied or mentioned_in(c, text))


# ------------------------------------------------------------------ parts of the score


def _coverage(evidence: list[SkillEvidence], kind: str) -> tuple[bool, float, str]:
    if not evidence:
        return False, 0.0, f"The post lists no {kind} skills."
    got = sum(e.credit for e in evidence)
    full = sum(1 for e in evidence if e.credit == 1)
    half = sum(1 for e in evidence if e.credit == 0.5)
    reason = f"You show {full} of {len(evidence)} {kind} skills"
    reason += f", and a related skill for {half} more." if half else "."
    return True, got / len(evidence), reason


def _months(start: date, end: date) -> int:
    return max(0, (end.year - start.year) * 12 + end.month - start.month + 1)


def _merged_months(spans: list[tuple[date, date]]) -> int:
    total, cur_s, cur_e = 0, None, None
    for s, e in sorted(spans):
        if cur_e is None or s > cur_e:
            if cur_s is not None and cur_e is not None:
                total += _months(cur_s, cur_e)
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_s is not None and cur_e is not None:
        total += _months(cur_s, cur_e)
    return total


def experience_months(c: Candidate, jd_canon: set[str], today: date) -> tuple[int, int]:
    """(relevant months, all months). Overlapping jobs are not counted twice."""
    all_spans, relevant = [], []
    for x in c.experiences:
        if x.start is None:
            continue
        end = min(x.end or today, today)
        if end < x.start:
            continue
        all_spans.append((x.start, end))
        if _uses_any(x.tech_stack, _lower(x.role, x.text), jd_canon):
            relevant.append((x.start, end))
    return _merged_months(relevant), _merged_months(all_spans)


def _experience(c: Candidate, job: JobFacts, jd_canon: set[str], today: date):
    if job.min_years is None:
        return False, 0.0, "The post does not ask for a number of years."
    rel, total = experience_months(c, jd_canon, today)
    effective = rel + 0.5 * (total - rel)  # unrelated work still counts, at half
    if job.min_years == 0:
        return True, 1.0, "No previous experience is needed."
    need = job.min_years * 12
    years = f"{job.min_years:g} year{'s' if job.min_years != 1 else ''}"
    reason = f"About {rel} months of related experience"
    if total > rel:
        reason += f" (+{total - rel} other)"
    return True, min(1.0, effective / need), f"{reason}; the post asks for {years}."


def _projects(c: Candidate, jd_canon: set[str], names: dict[str, str]):
    if not jd_canon:
        return False, 0.0, "The post lists no skills to compare projects with.", None
    best: tuple[int, ProjectFact | None, list[str]] = (0, None, [])
    for p in c.projects:
        hits = _uses_any(p.tech_stack, _lower(p.title, p.text), jd_canon)
        if len(hits) > best[0]:
            best = (len(hits), p, hits)
    n, proj, hits = best
    if proj is None:
        msg = "No project uses the post's skills." if c.projects else "No projects found."
        return True, 0.0, msg, None
    target = min(PROJECT_TARGET, len(jd_canon))
    shown = ", ".join(names[h] for h in hits[:4])
    return True, min(1.0, n / target), f'Best project "{proj.title}" uses {shown}.', (proj, hits)


_LEVELS: list[tuple[int, str]] = [
    (4, r"ph\.?\s?d|doctorate"),
    (
        3,
        r"master|m\.?\s?tech|m\.e\.|m\.s\.?(?=\s|$)|\bms\b|m\.?sc|\bmca\b|\bmba\b"
        r"|\bm\.a\.?(?=\s|$)|\bma\b|\bm\.?com\b|post\s?graduate",
    ),
    (
        2,
        r"bachelor|b\.?\s?tech|b\.e\b|b\.e\.|b\.s\.?(?=\s|$)|\bbs\b|b\.?sc|\bbca\b|\bbba\b"
        r"|\bb\.a\.?(?=\s|$)|\bba\b|\bb\.?com\b|undergrad",
    ),
    (1, r"diploma"),
]
_FIELDS = {
    "computing": r"computer|\bcs\b|\bcse\b|information technology|\bit\b|software|computing"
    r"|data science|artificial intelligence|\bai\b|\bmca\b|\bbca\b",
    "engineering": r"engineering|electronic|electrical|\bece\b|\beee\b|mechanical|b\.?\s?tech",
    "science": r"mathematic|\bmaths?\b|statistic|physics|science",
}


def degree_level(text: str | None) -> int | None:
    """Lowest degree level named in the text (a requirement's minimum, or a degree's level)."""
    if not text:
        return None
    t = text.lower()
    found = [lvl for lvl, pat in _LEVELS if re.search(pat, t)]
    if found:
        return min(found)
    return 2 if re.search(r"\bdegree\b|\bgraduate\b", t) else None  # plain "degree" = bachelor


def _field_groups(text: str) -> set[str]:
    t = text.lower()
    return {g for g, pat in _FIELDS.items() if re.search(pat, t)}


def _education(c: Candidate, job: JobFacts):
    req = job.education_req
    if not req:
        return False, 0.0, "The post has no education requirement."
    if not c.educations:
        return True, 0.0, "No education found. Add it to your profile."
    req_level = degree_level(req)
    degrees = [f"{e.degree or ''} {e.field or ''}" for e in c.educations]
    levels = [lvl for d in degrees if (lvl := degree_level(d))]
    have = max(levels) if levels else None
    lenient = bool(re.search(r"equivalent|or experience", req.lower()))
    if req_level is None or (have is not None and have >= req_level):
        level_score, level_msg = 1.0, "Your degree level fits"
    elif have is None:
        level_score, level_msg = 0.5, "Your degree level could not be read"
    else:
        level_score = 0.4 if have == req_level - 1 else 0.0
        level_msg = "Your degree is below the level asked for"
    if lenient:
        level_score = max(level_score, 0.7)

    req_fields = _field_groups(re.sub(r"b\.?\s?tech|b\.e\.?", "", req.lower()))
    mine = set().union(*(_field_groups(f"{e.degree or ''} {e.field or ''}") for e in c.educations))
    if not req_fields or req_fields & mine:
        field_score, field_msg = 1.0, ""
    elif "related" in req.lower() and mine:
        field_score, field_msg = 0.8, "; your field counts as related"
    else:
        field_score, field_msg = 0.5, "; your field is different from the one asked for"
    return True, level_score * field_score, f"{level_msg}{field_msg} (post: {req})."


def _city(loc: str) -> str:
    return re.split(r"[,(/|-]", loc.lower())[0].strip()


def _qualifications(c: Candidate, job: JobFacts, today: date):
    checks: list[tuple[float, str]] = []
    if job.work_mode == "remote":
        checks.append((1.0, "remote role"))
    elif job.location and c.location:
        city = _city(job.location)
        if city and (city in c.location.lower() or _city(c.location) in job.location.lower()):
            checks.append((1.0, f"you are in {job.location}"))
        else:
            checks.append((0.0, f"the role is in {job.location}, you are in {c.location}"))
    grad = c.graduation_year or max((e.end_year for e in c.educations if e.end_year), default=None)
    if grad and job.job_type == "internship":
        if grad >= today.year:
            checks.append((1.0, "you are still studying"))
        else:
            checks.append((0.5, f"you graduated in {grad}; some internships are for students"))
    elif grad and job.job_type == "full_time":
        if grad <= today.year + 1:
            checks.append((1.0, f"you graduate by {grad}"))
        else:
            checks.append((0.0, f"you graduate in {grad}; full-time roles usually need a degree"))
    if not checks:
        return False, 0.0, "Location and graduation year could not be compared."
    value = sum(v for v, _ in checks) / len(checks)
    text = "; ".join(m for _, m in checks)
    return True, value, text[0].upper() + text[1:] + "."


# ------------------------------------------------------------------ main


def score_match(c: Candidate, job: JobFacts, today: date | None = None) -> MatchResult:
    today = today or date.today()
    idx = _SkillIndex(c)
    req_ev = [idx.evidence(s, True) for s in job.required_skills]
    req_canon = {canonical_skill(s) for s in job.required_skills}
    pref_ev = [
        idx.evidence(s, False) for s in job.preferred_skills if canonical_skill(s) not in req_canon
    ]
    names = {canonical_skill(e.skill): e.skill for e in req_ev + pref_ev}
    jd_canon = set(names)

    proj_app, proj_val, proj_reason, best_project = _projects(c, jd_canon, names)
    parts = {
        "required_skills": _coverage(req_ev, "required"),
        "preferred_skills": _coverage(pref_ev, "nice-to-have"),
        "experience": _experience(c, job, jd_canon, today),
        "projects": (proj_app, proj_val, proj_reason),
        "education": _education(c, job),
        "qualifications": _qualifications(c, job, today),
    }
    applicable_weight = sum(WEIGHTS[k] for k, (app, _, _) in parts.items() if app)
    components = []
    for key, (app, value, reason) in parts.items():
        max_points = WEIGHTS[key] / applicable_weight * 100 if app and applicable_weight else 0.0
        components.append(
            ScoreComponent(
                key=key,
                label=LABELS[key],
                weight=WEIGHTS[key],
                applicable=app,
                value=round(value, 3),
                max_points=round(max_points, 1),
                points=round(value * max_points, 1),
                reason=reason,
            )
        )
    score = round(sum(c_.value * c_.max_points for c_ in components))

    note = None
    if applicable_weight == 0:
        note = "The post has too few details to score."
    elif applicable_weight < 50:
        note = "Few requirements were found in the post, so this score is rough."

    skills = req_ev + pref_ev
    return MatchResult(
        score=score,
        components=components,
        skills=skills,
        matched_skills=[e.skill for e in skills if e.credit > 0],
        missing_skills=[e.skill for e in req_ev if e.credit == 0],
        suggestions=_suggestions(c, job, req_ev, pref_ev, parts, best_project, names, today),
        note=note,
    )


def _suggestions(c, job, req_ev, pref_ev, parts, best_project, names, today) -> list[str]:
    tips: list[str] = []
    for e in [e for e in req_ev if e.credit == 0][:3]:
        if c.profile_skills is not None and canonical_skill(e.skill) in c.profile_skills:
            tips.append(
                f'"{e.skill}" is in your profile but not in this resume. Add it if you used it.'
            )
        else:
            tips.append(
                f'The post asks for "{e.skill}", which is not in your profile. If you '
                "know it, add it; if not, it is a gap to mention honestly or learn."
            )
    for e in [e for e in req_ev + pref_ev if e.how == "related"][:2]:
        tips.append(
            f"You have {e.source.removeprefix('related: ')}, which is close to "
            f'"{e.skill}". Say so in your email or cover note.'
        )
    if best_project:
        proj, hits = best_project
        shown = ", ".join(names[h] for h in hits[:3])
        tips.append(f'Lead with your project "{proj.title}": it uses {shown} from the post.')
    app, value, _ = parts["experience"]
    if app and value < 1 and job.min_years:
        tips.append(
            f"The post asks for {job.min_years:g}+ years. Point to projects and "
            "internships that show the same skills."
        )
    app, value, _ = parts["education"]
    if app and not c.educations:
        tips.append("Add your education to your profile so it can be compared.")
    app, value, reason = parts["qualifications"]
    if app and value < 1 and "the role is in" in reason.lower():
        tips.append("The role is in another city. Mention whether you can relocate.")
    return tips[:6]


# Public name for other agents (cold email picks the best project/job the same way).
uses_skills = _uses_any
