"""20-post batch check for the cold email pipeline (live LLM; free tier, slow on purpose).

Run from backend/:  ..\\.venv\\Scripts\\python.exe -m tests.fixtures.email_batch
For each of the 20 sample posts: analyze it (recorded answers are reused), write an email
for the fictional candidate in a rotating style, and record whether every rule passed.
Writes tests/fixtures/email_batch/report.json and report.md after every post, and resumes
from report.json: when the free daily quota runs out it stops, and the next run (after the
quota resets) only writes the posts still missing. Start over with --fresh.
"""

import json
import sys
import time
from datetime import date
from pathlib import Path

from app.agents.cold_email import JobBrief, build_facts, generate_email
from app.agents.jd_analyzer import PROMPT_VERSION, clean_extraction
from app.agents.matcher import JobFacts, score_match
from app.llm.base import LLMBusyError, get_llm, load_prompt
from app.schemas.job import JDExtraction
from tests.fixtures.candidate import CANDIDATE, PERSON
from tests.fixtures.jds import BATCH

HERE = Path(__file__).parent
RECORDED = HERE / "jd_recorded"
OUT = HERE / "email_batch"
STYLES = ["natural", "direct", "technical"]
TODAY = date(2026, 12, 6)


class QuotaUsedUp(Exception):
    pass


def patient(fn):
    """Call fn, waiting out short free-tier rate limits; give up on long (daily) ones."""
    long_waits = 0
    for _ in range(10):
        try:
            return fn()
        except LLMBusyError as e:
            wait = int(e.extra.get("retry_after_seconds", 20)) + 2
            long_waits += wait > 120
            if long_waits >= 2:
                raise QuotaUsedUp from e
            print(f"  rate limited, waiting {wait}s")
            time.sleep(wait)
    raise QuotaUsedUp


def extraction(llm, name: str, text: str) -> JDExtraction:
    path = RECORDED / f"{name}.json"
    if path.exists():
        return JDExtraction.model_validate(json.loads(path.read_text(encoding="utf-8"))["answer"])
    r = patient(lambda: llm.complete_structured(
        system=load_prompt(PROMPT_VERSION), user=f"<job_post>\n{text}\n</job_post>",
        schema=JDExtraction, prompt_version=PROMPT_VERSION))  # fmt: skip
    record = {"model": r.model, "prompt_version": PROMPT_VERSION,
              "answer": r.value.model_dump(mode="json")}  # fmt: skip
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return r.value


def write_report(rows: list[dict], model: str) -> None:
    (OUT / "report.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n",
                                     encoding="utf-8")  # fmt: skip
    passed = sum(r["ok"] for r in rows)
    first = sum(r["ok"] and r["rounds"] == 1 for r in rows)
    lines = [
        f"# Cold email batch check ({len(rows)} of {len(BATCH)} fictional posts, live model)",
        "",
        f"Date: {TODAY.isoformat()} · model: {model}",
        f"- Passed every rule: **{passed}/{len(rows)}** (first round: {first})",
        f"- LLM calls: {sum(r['llm_calls'] for r in rows)}, "
        f"tokens: {sum(r['tokens'] for r in rows):,}",
        "",
        "| Post | Style | Match | Words | Rounds | Result |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        result = "pass" if r["ok"] else "FAIL: " + "; ".join(r["failed"])
        lines.append(f"| {r['post']} | {r['style']} | {r['match_score']} | {r['words']} | "
                     f"{r['rounds']} | {result} |")  # fmt: skip
    lines += ["", "## Emails", ""]
    for r in rows:
        lines += [f"### {r['post']} ({r['style']})", "", f"**Subject:** {r['subject']}", "",
                  r["message"], ""]  # fmt: skip
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    llm = get_llm()
    report = OUT / "report.json"
    rows: list[dict] = []
    if report.exists() and "--fresh" not in sys.argv:
        rows = json.loads(report.read_text(encoding="utf-8"))
    done = {r["post"] for r in rows}
    try:
        for i, (name, text) in enumerate(BATCH.items()):
            if name in done:
                continue
            style = STYLES[i % 3]
            a = clean_extraction(extraction(llm, name, text), text, None)
            jf = JobFacts(a.required_skills, a.preferred_skills, a.min_years, a.education_req,
                          str(a.job_type), a.work_mode, a.location)  # fmt: skip
            match = score_match(CANDIDATE, jf, TODAY)
            brief = JobBrief(a.company_name or "your company", a.title or "the role",
                             a.recruiter_name, a.location, a.responsibilities, a.summary,
                             a.required_skills, a.preferred_skills, text)  # fmt: skip
            facts = build_facts(PERSON, CANDIDATE, match, brief, TODAY)
            g = patient(lambda f=facts, s=style: generate_email(llm, f, s, PERSON.full_name))
            failed = [c.message for c in g.checks if not c.ok]
            print(f"{name:18} {style:9} score={match.score:3} rounds={g.rounds} "
                  f"{'OK' if g.ok else 'FAIL ' + '; '.join(failed)}")  # fmt: skip
            rows.append({"post": name, "style": style, "match_score": match.score, "ok": g.ok,
                         "rounds": g.rounds, "llm_calls": g.llm_calls,
                         "tokens": g.prompt_tokens + g.completion_tokens,
                         "words": next(c.message for c in g.checks if c.key == "length").split()[0],
                         "failed": failed, "subject": g.subject, "message": g.message,
                         "facts": facts.lines})  # fmt: skip
            write_report(rows, llm.model)
    except QuotaUsedUp:
        print("\nFree daily quota used up; run again later to finish the remaining posts.")
    write_report(rows, llm.model)
    passed = sum(r["ok"] for r in rows)
    print(f"\n{passed}/{len(rows)} passed every rule ({len(rows)} of {len(BATCH)} posts done)")


if __name__ == "__main__":
    main()
