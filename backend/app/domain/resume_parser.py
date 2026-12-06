"""Rule-based resume reader: lines -> a draft of profile data for you to review.

Nothing here is ever saved to the profile directly. The result is a *draft*
(`ResumeExtraction`): the UI shows it, you tick and edit items, and only then
are they added (see services/resumes.apply_to_profile).

Design:
1. Find section headings ("Education", "Technical Skills", ...).
2. The part above the first heading holds name and contact details.
3. Each section is split into entries: a heading line (bold, or carrying a
   date or "|") starts an entry; bullets and wrapped lines belong to it.
4. Small field rules per section (dates, degree, grade, role vs company).

It never invents data: a field it cannot find stays empty.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from app.domain.pdf_lines import Line, clean_text
from app.domain.skills import canonical_skill

PARSER_VERSION = "rules-1"

# ---------------------------------------------------------------- headings

SECTION_HEADINGS: dict[str, str] = {}
for _section, _names in {
    "summary": ["summary", "professional summary", "profile", "profile summary", "objective",
                "career objective", "about", "about me"],
    "education": ["education", "academic details", "academics", "educational qualifications",
                  "education details", "academic background", "qualifications"],
    "experience": ["experience", "work experience", "professional experience", "internships",
                   "internship", "internship experience", "employment", "employment history",
                   "work history", "industry experience", "experience internships"],
    "projects": ["projects", "academic projects", "personal projects", "key projects",
                 "technical projects", "project", "project work", "selected projects",
                 "major projects"],
    "skills": ["skills", "technical skills", "skills and tools", "key skills", "core skills",
               "technical proficiency", "technologies", "tech stack", "skill set", "skillset",
               "technical skills and interests", "tools and technologies", "core competencies"],
    "achievements": ["achievements", "awards", "honors", "honours", "awards and achievements",
                     "achievements and awards", "honors and awards", "accomplishments",
                     "certifications", "certificates", "certifications and achievements",
                     "achievements and certifications", "awards and honors"],
    "other": ["extracurricular activities", "extra curricular activities", "extracurriculars",
              "positions of responsibility", "position of responsibility", "leadership",
              "volunteering", "volunteer experience", "publications", "relevant coursework",
              "coursework", "interests", "hobbies", "languages", "references", "activities",
              "declaration", "personal details"],
}.items():  # fmt: skip
    for _n in _names:
        SECTION_HEADINGS[_n] = _section


def heading_of(line: Line) -> str | None:
    """Section key if this line is a section heading, else None."""
    words = line.text.split()
    if not words or len(words) > 6:
        return None
    key = re.sub(r"[^a-z ]", " ", line.text.lower().replace("&", " and "))
    key = " ".join(key.split())
    return SECTION_HEADINGS.get(key)


# ---------------------------------------------------------------- small patterns

BULLET_RE = re.compile(r"^[•●▪■◦‣⁃∙·➢➤"
                       r"–—*\-]\s*")  # fmt: skip
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w/])\+?\d[\d\s().-]{7,}\d(?![\w/])")
URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s|,()]*)?", re.IGNORECASE
)
YEAR = r"(?:19|20)\d{2}"
MONTHS = {
    m: i + 1
    for i, names in enumerate([
        ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
        ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
        ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
        ("dec", "december"),
    ])
    for m in names
}  # fmt: skip
MONTH = r"(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
ONE_DATE = rf"(?:{MONTH}\s*,?\s*{YEAR}|(?:0?[1-9]|1[0-2])\s*/\s*{YEAR}|{YEAR})"
PRESENT = r"(?:present|current|now|ongoing|till date|today)"
DATE_RANGE_RE = re.compile(
    rf"(?P<a>{ONE_DATE})\s*(?:-|–|—|to|until|till)\s*(?P<b>{ONE_DATE}|{PRESENT})"
    rf"|(?P<single>{ONE_DATE})",
    re.IGNORECASE,
)
GRADE_RE = re.compile(
    r"(?:(?:c\.?g\.?p\.?a|s\.?g\.?p\.?a|g\.?p\.?a|cpi|percentage|score|grade|marks)\s*[:\-]?\s*"
    r"(?P<g1>\d{1,3}(?:\.\d+)?\s*(?:/\s*\d+(?:\.\d+)?|%)?))"
    r"|(?P<g2>\d{1,3}(?:\.\d+)?\s*%)",
    re.IGNORECASE,
)
DEGREE_RE = re.compile(
    r"\b(?:B\.?\s?Tech|M\.?\s?Tech|B\.?\s?E\b\.?|M\.?\s?E\b\.?|B\.?\s?Sc|M\.?\s?Sc|B\.?\s?C\.?A|"
    r"M\.?\s?C\.?A|B\.?\s?Com|M\.?\s?Com|B\.?\s?B\.?A|M\.?\s?B\.?A|B\.?\s?S\b\.?|M\.?\s?S\b\.?|"
    r"B\.?\s?A\b\.?|M\.?\s?A\b\.?|Ph\.?\s?D|Bachelor(?:'s)?(?: of [A-Za-z ]+)?|"
    r"Master(?:'s)?(?: of [A-Za-z ]+)?|Diploma|Integrated M\.?\s?Tech|Dual Degree|"
    r"Intermediate|Higher Secondary|Senior Secondary|Secondary|SSC|HSC|CBSE|ICSE|"
    r"Class\s+(?:XII|X|12|10)(?:th)?\b|(?:10|12)th(?: Grade| Standard)?)",
    re.IGNORECASE,
)
INSTITUTION_RE = re.compile(
    r"\b(?:university|institute|college|school|academy|iit|iiit|nit|bits|vidyalaya|"
    r"polytechnic|universit[àé]|hochschule)\b",
    re.IGNORECASE,
)
ROLE_RE = re.compile(
    r"\b(?:intern|internship|engineer|developer|analyst|scientist|manager|lead|associate|"
    r"consultant|researcher|research assistant|assistant|designer|trainee|fellow|architect|"
    r"administrator|specialist|programmer|sde|swe|member of technical staff|co-?founder|"
    r"founder|apprentice|teaching assistant|volunteer)\b",
    re.IGNORECASE,
)
TECH_LABEL_RE = re.compile(
    r"^(?:tech(?:nologies|nology)?(?:\s*stack)?|tools(?:\s*used)?|built with|stack|"
    r"skills used|environment)\s*[:\-]\s*(?P<rest>.+)$",
    re.IGNORECASE,
)
SPLIT_SKILLS_RE = re.compile(r"\s*(?:,|;|\||•|·|•|\s{2,})\s*")
CODING_SITES = ("leetcode", "codeforces", "codechef", "hackerrank", "hackerearth", "kaggle",
                "geeksforgeeks", "gfg", "topcoder", "atcoder")  # fmt: skip

LANGUAGES = {
    "python",
    "java",
    "c",
    "c++",
    "c#",
    "javascript",
    "typescript",
    "go",
    "rust",
    "kotlin",
    "swift",
    "r",
    "matlab",
    "php",
    "ruby",
    "scala",
    "sql",
    "html",
    "css",
    "bash",
    "dart",
    "verilog",
    "vhdl",
    "assembly",
    "perl",
    "julia",
    "solidity",
    "shell",
    "embedded c",
}
SKILL_LABEL_CATEGORY = [
    (re.compile(r"language", re.I), "language"),
    (re.compile(r"framework|librar", re.I), "framework"),
    (re.compile(r"tool|platform|technolog|database|cloud|devops|software|ide", re.I), "tool"),
    (re.compile(r"concept|area|domain|core|course|fundamental|interest", re.I), "concept"),
]


# ---------------------------------------------------------------- output types


@dataclass
class Entry:
    header: list[Line] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)
    para: list[str] = field(default_factory=list)
    bullet_x: float | None = None

    @property
    def header_text(self) -> str:
        return "  ".join(ln.text for ln in self.header)

    @property
    def links(self) -> list[str]:
        return [u for ln in self.header for u in ln.links]


def _is_bullet(text: str) -> bool:
    return bool(BULLET_RE.match(text)) and len(text) > 2


def _strip_bullet(text: str) -> str:
    return BULLET_RE.sub("", text, count=1).strip()


# ---------------------------------------------------------------- dates


def _to_date(s: str, end: bool) -> date | None:
    s = s.strip().lower().rstrip(".")
    if re.fullmatch(PRESENT, s, re.IGNORECASE):
        return None
    year_m = re.search(YEAR, s)
    if not year_m:
        return None
    year = int(year_m.group())
    month = None
    mm = re.match(r"([a-z]+)", s)
    if mm and mm.group(1) in MONTHS:
        month = MONTHS[mm.group(1)]
    nm = re.match(r"(\d{1,2})\s*/", s)
    if nm:
        month = int(nm.group(1))
    if month is None:
        month = 12 if end else 1
    return date(year, month, 1)


@dataclass
class DateRange:
    start: date | None = None
    end: date | None = None
    ongoing: bool = False
    found: bool = False


def find_dates(text: str) -> tuple[DateRange, str]:
    """First date or date range in the text, and the text with it removed."""
    m = DATE_RANGE_RE.search(text)
    if not m:
        return DateRange(), text
    rest = (text[: m.start()] + " " + text[m.end() :]).strip()
    rest = re.sub(r"\s*[|,–—-]\s*$", "", re.sub(r"^\s*[|,–—-]\s*", "", rest))
    rest = re.sub(r"\(\s*\)", "", rest).strip()
    if m.group("single"):
        d = _to_date(m.group("single"), end=False)
        return DateRange(start=d, found=True), rest
    b = m.group("b")
    ongoing = bool(re.fullmatch(PRESENT, b.strip(), re.IGNORECASE))
    return (
        DateRange(
            start=_to_date(m.group("a"), end=False),
            end=None if ongoing else _to_date(b, end=True),
            ongoing=ongoing,
            found=True,
        ),
        rest,
    )


# ---------------------------------------------------------------- splitting


def split_sections(lines: list[Line]) -> tuple[list[Line], dict[str, list[Line]]]:
    header: list[Line] = []
    sections: dict[str, list[Line]] = {}
    current: str | None = None
    for ln in lines:
        key = heading_of(ln)
        if key:
            current = key
            sections.setdefault(key, [])
            continue
        if current is None:
            header.append(ln)
        else:
            sections[current].append(ln)
    return header, sections


def _looks_like_entry_header(ln: Line) -> bool:
    return ln.bold or ln.starts_bold or "|" in ln.text or bool(DATE_RANGE_RE.search(ln.text))


def split_entries(lines: list[Line]) -> list[Entry]:
    entries: list[Entry] = []
    cur: Entry | None = None
    any_bold = any(ln.bold or ln.starts_bold for ln in lines)
    for ln in lines:
        text = ln.text
        if _is_bullet(text):
            if cur is None:
                cur = Entry()
                entries.append(cur)
            cur.bullets.append(_strip_bullet(text))
            cur.bullet_x = ln.x0
            continue

        in_body = cur is not None and (cur.bullets or cur.para)
        if cur is not None and cur.bullets:
            # Wrapped bullet text sits to the right of the bullet, or starts lowercase.
            indented = cur.bullet_x is not None and ln.x0 > cur.bullet_x + 2
            if (indented or text[:1].islower()) and not (ln.bold or ln.starts_bold):
                cur.bullets[-1] += " " + text
                continue

        date_only = bool(DATE_RANGE_RE.fullmatch(text.strip()))
        if cur is not None and date_only and not cur.bullets:
            cur.header.append(ln)
            continue

        # Without any bold text to go by, every non-bullet line after bullets is a new entry.
        header_like = _looks_like_entry_header(ln) if any_bold else True
        if cur is None or (in_body and header_like):
            cur = Entry(header=[ln])
            entries.append(cur)
        elif not cur.bullets and not cur.para and (header_like or len(cur.header) < 2):
            cur.header.append(ln)
        else:
            cur.para.append(text)
    return entries


# ---------------------------------------------------------------- field rules


def _split_parts(text: str) -> list[str]:
    parts = re.split(r"\s*(?:\||\s{2,}|\s[–—-]\s|,\s(?=[A-Z])|\s@\s|\sat\s)\s*", text)
    return [p.strip(" ,|–—-") for p in parts if p and p.strip(" ,|–—-")]


def _split_skill_list(text: str) -> list[str]:
    items = []
    for raw in SPLIT_SKILLS_RE.split(text):
        item = raw.strip(" .:;-–")
        if not item or len(item) > 60:
            continue
        items.append(item)
    return items


def _tech_from_lines(texts: list[str]) -> tuple[list[str], list[str]]:
    """Pull "Tech stack: a, b" lines out; return (tech, remaining lines)."""
    tech: list[str] = []
    rest: list[str] = []
    for t in texts:
        m = TECH_LABEL_RE.match(t)
        if m:
            tech.extend(_split_skill_list(m.group("rest")))
        else:
            rest.append(t)
    return tech, rest


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for i in items:
        key = canonical_skill(i)
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def parse_projects(lines: list[Line]) -> list[dict]:
    projects = []
    for e in split_entries(lines):
        if not e.header and not e.bullets:
            continue
        header_lines = [ln.text for ln in e.header]
        tech, header_lines = _tech_from_lines(header_lines)
        bullet_tech, bullets = _tech_from_lines(e.bullets)
        para_tech, para = _tech_from_lines(e.para)
        tech += bullet_tech + para_tech
        # Title (and "| tech") come from the first line; later header lines are
        # dates or a description.
        first, *more = header_lines or [""]
        _dates, header = find_dates(first)
        extra_lines = [find_dates(t)[1] for t in more]
        para = [t for t in extra_lines if t] + para
        parts = _split_parts(header) or ["Untitled project"]
        title = parts[0]
        for extra in parts[1:]:
            if not URL_RE.fullmatch(extra) and extra.lower() not in {"link", "github", "demo"}:
                tech.extend(_split_skill_list(extra))
        url = next((u for u in e.links if u.startswith("http")), None)
        if url is None:
            m = re.search(r"https?://\S+|github\.com/\S+", header)
            url = _norm_url(m.group()) if m else None
        projects.append({
            "title": title[:200],
            "description": " ".join(para)[:5000] or None,
            "tech_stack": _dedupe(tech)[:50],
            "url": url,
            "highlights": [b[:500] for b in bullets][:20],
        })  # fmt: skip
    return projects


def parse_experiences(lines: list[Line]) -> list[dict]:
    out = []
    for e in split_entries(lines):
        header = "  ".join(ln.text for ln in e.header)
        dates, header = find_dates(header)
        parts = _split_parts(header)
        role = next((p for p in parts if ROLE_RE.search(p)), None)
        others = [p for p in parts if p != role]
        company = others[0] if others else None
        location = others[1] if len(others) > 1 else None
        tech, bullets = _tech_from_lines(e.bullets + e.para)
        kind = "internship" if re.search(r"\bintern", header, re.IGNORECASE) else "job"
        out.append({
            "kind": kind,
            "company": (company or "")[:200],
            "role": (role or "")[:200],
            "location": location[:200] if location else None,
            "start_date": _iso(dates.start),
            "end_date": _iso(dates.end),
            "description": "\n".join(bullets)[:5000] or None,
            "tech_stack": _dedupe(tech)[:50],
        })  # fmt: skip
    return out


def parse_educations(lines: list[Line]) -> list[dict]:
    # Education is often plain lines without bullets: start a new entry at each
    # institution name.
    groups: list[list[str]] = []
    for ln in lines:
        text = _strip_bullet(ln.text) if _is_bullet(ln.text) else ln.text
        last = groups[-1] if groups else []
        last_has_inst = any(INSTITUTION_RE.search(t) for t in last)
        last_has_degree = any(DEGREE_RE.search(t) for t in last)
        new_inst = INSTITUTION_RE.search(text) and (not groups or last_has_inst)
        # "B.Tech ..." after a finished entry (has school and degree) starts the next one.
        new_degree = DEGREE_RE.search(text) and last_has_inst and last_has_degree
        if new_inst or new_degree:
            groups.append([text])
        elif groups:
            groups[-1].append(text)
        else:
            groups.append([text])

    out = []
    for g in groups:
        joined = "  ".join(g)
        inst_line = next((t for t in g if INSTITUTION_RE.search(t)), g[0])
        dates, _ = find_dates(joined)
        grade_m = GRADE_RE.search(joined)
        grade = (grade_m.group("g1") or grade_m.group("g2")).replace(" ", "") if grade_m else None
        degree_m = DEGREE_RE.search(joined)
        degree = degree_m.group().strip() if degree_m else None
        field_of_study = None
        if degree_m:
            after = joined[degree_m.end() :]
            fm = re.match(
                r"\s*(?:\(|in\s+|,\s*|-\s*|–\s*|:\s*)([A-Za-z&/ .]+?)(?:\)|\s{2,}|,|;|\||$|\d)",
                after,
            )  # noqa: E501
            if fm and len(fm.group(1).strip()) > 2:
                field_of_study = fm.group(1).strip(" .")
        institution = _clean_institution(inst_line, degree)
        start_year = dates.start.year if dates.start and dates.end else None
        end_year = (dates.end or dates.start).year if (dates.end or dates.start) else None
        if dates.ongoing and dates.start:
            start_year, end_year = dates.start.year, None
        out.append({
            "institution": institution[:300] or "Unknown institution",
            "degree": degree[:200] if degree else None,
            "field": field_of_study[:200] if field_of_study else None,
            "start_year": start_year,
            "end_year": end_year,
            "grade": grade[:50] if grade else None,
        })  # fmt: skip
    return out


def _clean_institution(text: str, degree: str | None) -> str:
    _, text = find_dates(text)
    text = GRADE_RE.sub("", text)
    # Commas stay: "Institute of Technology, Warangal" is one name.
    parts = [p.strip(" ,|–—-") for p in re.split(r"\s*(?:\||\s{2,}|\s[–—-]\s)\s*", text)]
    parts = [p for p in parts if p]
    inst = next((p for p in parts if INSTITUTION_RE.search(p)), parts[0] if parts else "")
    if degree and degree in inst and not INSTITUTION_RE.search(inst.replace(degree, "")):
        inst = inst.replace(degree, "")
    return inst.strip(" ,|–-")


def parse_achievements(lines: list[Line]) -> list[dict]:
    items: list[str] = []
    last_x: float | None = None
    for ln in lines:
        if _is_bullet(ln.text):
            items.append(_strip_bullet(ln.text))
            last_x = ln.x0
        elif items and last_x is not None and (ln.x0 > last_x + 2 or ln.text[:1].islower()):
            items[-1] += " " + ln.text
        else:
            items.append(ln.text)
            last_x = None
    out = []
    for text in items:
        m = re.search(rf"{MONTH}\s*,?\s*{YEAR}", text, re.IGNORECASE)
        achieved_on = None
        if m and not DATE_RANGE_RE.search(text[: m.start()] + text[m.end() :]):
            achieved_on = _to_date(m.group(), end=False)
            text = re.sub(r"\s*[,|–—-]?\s*$", "", (text[: m.start()] + text[m.end() :]).strip())
        out.append({
            "title": text[:300],
            "description": None,
            "achieved_on": _iso(achieved_on),
        })  # fmt: skip
    return out


def _skill_category(name: str, label: str | None) -> str:
    if label:
        for rx, cat in SKILL_LABEL_CATEGORY:
            if rx.search(label):
                return cat
    return "language" if canonical_skill(name) in LANGUAGES else "other"


def parse_skills(lines: list[Line]) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for ln in lines:
        text = _strip_bullet(ln.text) if _is_bullet(ln.text) else ln.text
        label = None
        m = re.match(r"^([A-Za-z &/()\-]{2,40}?)\s*[:\-–]\s+(.+)$", text)
        if m:
            label, text = m.group(1), m.group(2)
        for item in _split_skill_list(text):
            prof = None
            pm = re.match(r"^(.+?)\s*\((beginner|intermediate|advanced|expert|basic|proficient)\)$",
                          item, re.IGNORECASE)  # fmt: skip
            if pm:
                item, prof = pm.group(1), pm.group(2).capitalize()
            key = canonical_skill(item)
            if key in seen or len(item) < 1:
                continue
            seen.add(key)
            category = _skill_category(item, label)
            out.append({"name": item, "category": category, "proficiency": prof})
    return out


# ---------------------------------------------------------------- contact


def _norm_url(u: str) -> str:
    u = u.strip().rstrip(".,;)")
    if not re.match(r"https?://", u, re.IGNORECASE):
        u = "https://" + u
    return u


def parse_contact(header: list[Line], all_lines: list[Line]) -> dict:
    head_text = "\n".join(ln.text for ln in header) or "\n".join(ln.text for ln in all_lines[:8])
    full_text = "\n".join(ln.text for ln in all_lines)
    links = [u for ln in (header or all_lines[:8]) for u in ln.links]
    no_emails = EMAIL_RE.sub(" ", head_text)
    links += [m.group() for m in URL_RE.finditer(no_emails)]

    name = None
    for ln in header[:4] or all_lines[:3]:
        t = ln.text.strip()
        if (
            re.fullmatch(r"[A-Za-z][A-Za-z.' -]{1,60}", t)
            and 1 <= len(t.split()) <= 5
            and not heading_of(ln)
        ):
            name = t.title() if t.isupper() else t
            break

    email = None
    for src in (head_text, full_text):
        m = EMAIL_RE.search(src)
        if m:
            email = m.group()
            break
    if email is None:
        email = next((u[7:] for u in links if u.lower().startswith("mailto:")), None)

    phone = None
    for m in PHONE_RE.finditer(head_text):
        digits = re.sub(r"\D", "", m.group())
        if 10 <= len(digits) <= 15 and not DATE_RANGE_RE.fullmatch(m.group().strip()):
            phone = m.group().strip()
            break

    github = linkedin = portfolio = None
    for raw in links:
        low = raw.lower()
        if low.startswith(("mailto:", "tel:")):
            continue
        u = _norm_url(raw)
        gm = re.match(r"https?://(?:www\.)?github\.com/([A-Za-z0-9-]+)", u, re.IGNORECASE)
        lm = re.match(r"https?://(?:[a-z]{2,3}\.)?(?:www\.)?linkedin\.com/in/([^/?#\s]+)", u,
                      re.IGNORECASE)  # fmt: skip
        if gm and not github:
            github = f"https://github.com/{gm.group(1)}"
        elif lm and not linkedin:
            linkedin = f"https://www.linkedin.com/in/{lm.group(1)}"
        elif (
            not gm and not lm and not portfolio
            and not any(site in low for site in CODING_SITES)
            and "@" not in low
        ):  # fmt: skip
            portfolio = u
    return {
        "full_name": name,
        "email": email,
        "phone": phone,
        "github_url": github,
        "linkedin_url": linkedin,
        "portfolio_url": portfolio,
    }


# ---------------------------------------------------------------- entry point


def parse_resume(lines: list[Line]) -> dict:
    """Return a draft `ResumeExtraction` dict. Never raises on odd layouts."""
    header, sections = split_sections(lines)
    warnings: list[str] = []
    if not sections:
        warnings.append(
            "No section headings were recognised, so only contact details were read. "
            "Add the rest by hand."
        )
    personal = parse_contact(header, lines)
    summary = " ".join(ln.text for ln in sections.get("summary", []))
    personal["summary"] = clean_text(summary)[:3000] or None

    projects = parse_projects(sections.get("projects", []))
    experiences = parse_experiences(sections.get("experience", []))
    skills = parse_skills(sections.get("skills", []))

    # Tech you listed under projects/experience is a skill you used.
    seen = {canonical_skill(s["name"]) for s in skills}
    for item in projects + experiences:
        for t in item["tech_stack"]:
            if canonical_skill(t) not in seen:
                seen.add(canonical_skill(t))
                category = _skill_category(t, None)
                skills.append({"name": t, "category": category, "proficiency": None})

    for x in experiences:
        if not x["company"] or not x["role"]:
            warnings.append("Some experience entries are missing a company or role. Check them.")
            break

    return {
        "parser_version": PARSER_VERSION,
        "personal": personal,
        "skills": skills[:150],
        "projects": projects[:30],
        "experiences": experiences[:30],
        "educations": parse_educations(sections.get("education", []))[:10],
        "achievements": parse_achievements(sections.get("achievements", []))[:50],
        "sections_found": sorted(sections),
        "warnings": warnings,
    }
