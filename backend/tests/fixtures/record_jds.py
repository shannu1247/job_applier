"""Record the real model's answers for the sample job posts (uses free-tier quota).

Run from backend/:  ..\\.venv\\Scripts\\python.exe -m tests.fixtures.record_jds
Re-record after changing the prompt version, then re-check the tests.
"""

import json
from pathlib import Path

from app.agents.jd_analyzer import PROMPT_VERSION
from app.llm.base import get_llm, load_prompt
from app.schemas.job import JDExtraction
from tests.fixtures.jds import ALL

OUT = Path(__file__).parent / "jd_recorded"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    llm = get_llm()
    for name, text in ALL.items():
        r = llm.complete_structured(
            system=load_prompt(PROMPT_VERSION),
            user=f"<job_post>\n{text}\n</job_post>",
            schema=JDExtraction,
            prompt_version=PROMPT_VERSION,
        )
        record = {"model": r.model, "prompt_version": PROMPT_VERSION,
                  "answer": r.value.model_dump(mode="json")}  # fmt: skip
        (OUT / f"{name}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")  # fmt: skip
        print(f"{name}: {r.latency_ms} ms, {r.prompt_tokens}+{r.completion_tokens} tokens")


if __name__ == "__main__":
    main()
