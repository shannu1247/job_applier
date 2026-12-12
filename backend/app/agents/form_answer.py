"""Answers to open questions on application forms ("Message / additional notes",
"Why do you want to join us?"), written by the LLM from your facts only.

- Which questions: free-text boxes the app could not fill from your profile. Never
  personal or factual questions only you can answer (salary, notice period, visa,
  start date, gender, ...): those are refused before the LLM is asked.
- Facts: the same fact list the cold email uses (your studies, matched skills, best
  job and project from the resume you attach) plus the job's analysis.
- Checks (code): length, banned phrases, placeholders, every name/skill/number traceable
  to your facts or the post. A failed check -> one more try with the problems listed.
- The answer is only a suggestion shown in the review screen: you edit it, save it into
  the page, and approve the submit yourself.
"""

import re
from dataclasses import dataclass

from pydantic import BaseModel

from app.agents.cold_email import AllowedFacts
from app.domain.email_rules import (
    BANNED_PHRASES,
    Check,
    count_words,
    find_banned,
    find_placeholders,
    unsupported_terms,
)
from app.llm.base import LLMProvider, load_prompt

ANSWER_PROMPT = "form_answer_v1"
MAX_ROUNDS = 2
TEXT_TYPES = {"text", "textarea"}
WRITABLE_SOURCES = {"needs_you", "you"}

# Questions only you can answer. The LLM never sees them.
_ONLY_YOU = re.compile(
    r"salary|\bctc\b|compensation|\bpay\b|stipend|expected|notice period|"
    r"start date|\bjoin(ing)? date|availab|\bvisa\b|sponsor|authori[sz]|work permit|relocat|"
    r"citizen|nationality|clearance|referr(al|ed)|how did you (hear|find|learn)|"
    r"\bc?gpa\b|percentage|\bmarks\b|address|pronoun|gender|\brace\b|ethnic|veteran|disab|"
    r"\bage\b|date of birth|\bdob\b|criminal|convict|years of experience|reason for leaving|"
    r"password|signature|\bname\b|e-?mail|phone|mobile|linkedin|github|website|portfolio|url",
    re.IGNORECASE,
)


def writable(field: dict) -> bool:
    """Whether the review screen offers "Write with AI" for this form field."""
    return (
        field.get("type") in TEXT_TYPES
        and field.get("source") in WRITABLE_SOURCES
        and not field.get("options")
        and not _ONLY_YOU.search(str(field.get("label") or ""))
    )


def word_limit(field: dict) -> int:
    return 150 if field.get("type") == "textarea" else 80


class AnswerParts(BaseModel):
    answer: str | None  # null: the facts do not answer this question
    reason: str


@dataclass
class WrittenAnswer:
    answer: str | None
    note: str
    checks: list[Check]
    llm_calls: int
    model: str

    @property
    def ok(self) -> bool:
        return self.answer is not None and all(c.ok for c in self.checks)


_LABEL = re.compile(r"\s*\(paragraph[^)]*\)")


def answer_facts(facts: AllowedFacts) -> list[str]:
    """The email's fact lines without its paragraph plan or attachment notes."""
    return [_LABEL.sub("", line) for line in facts.lines if not line.startswith("Resume")]


def check_answer(text: str, facts: AllowedFacts, max_words: int) -> list[Check]:
    words = count_words(text)
    banned = find_banned(text)
    holes = find_placeholders(text)
    unknown = unsupported_terms(text, facts.allowed_text, facts.allowed_skills)
    return [
        Check(key="length", ok=1 <= words <= max_words,
              message=f"{words} words (max {max_words})"),
        Check(key="banned", ok=not banned,
              message="No banned phrases" if not banned
              else "Banned phrase: " + "; ".join(f'"{b}"' for b in banned)),
        Check(key="placeholders", ok=not holes,
              message="No placeholders" if not holes else "Placeholder left: " + ", ".join(holes)),
        Check(key="facts", ok=not unknown,
              message="Every name, skill and number comes from your profile or the post"
              if not unknown else "Not in your profile or the post: " + ", ".join(unknown)),
    ]  # fmt: skip


def write_answer(
    llm: LLMProvider, facts: AllowedFacts, question: str, max_words: int
) -> WrittenAnswer:
    banned = "\n".join(f"- {b}" for b in BANNED_PHRASES)
    system = load_prompt(ANSWER_PROMPT).replace("{banned}", banned).replace("{max}", str(max_words))
    base = (
        "<facts>\n" + "\n".join(f"- {f}" for f in answer_facts(facts)) + "\n</facts>\n"
        f"<job>\n{facts.job_block}\n</job>\n<question>\n{question.strip()[:300]}\n</question>"
    )
    best: WrittenAnswer | None = None
    problems: list[str] = []
    model = llm.model
    for rnd in range(1, MAX_ROUNDS + 1):
        note = (
            "\n\nYour last answer failed these checks; fix them:\n- " + "\n- ".join(problems)
            if problems
            else ""
        )
        r = llm.complete_structured(
            system=system, user=base + note, schema=AnswerParts, prompt_version=ANSWER_PROMPT
        )
        model = r.model
        text = (r.value.answer or "").strip()
        if not text:
            return WrittenAnswer(
                None,
                "Your profile and resume don't answer this question. Write it yourself.",
                [],
                rnd,
                model,
            )
        checks = check_answer(text, facts, max_words)
        current = WrittenAnswer(text, "", checks, rnd, model)
        if best is None or sum(not c.ok for c in checks) < sum(not c.ok for c in best.checks):
            best = current
        if current.ok:
            current.note = "Written by AI from your profile, resume and the job post. Read it."
            return current
        problems = [c.message for c in checks if not c.ok]
    assert best is not None
    best.llm_calls = MAX_ROUNDS
    best.note = "Check this carefully: " + "; ".join(c.message for c in best.checks if not c.ok)
    return best
