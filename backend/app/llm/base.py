"""LLM layer: one small interface, so the provider can change without touching agents.

Agents call `complete_structured(...)` and get back a validated Pydantic object.
Providers log the model, prompt version, token counts and latency of every call,
but never the prompt or the answer (they contain job and profile text).
"""

import copy
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from app.core.errors import AppError

PROMPTS_DIR = Path(__file__).parent / "prompts"


class LLMError(AppError):
    """The AI step failed. The user can retry; nothing was saved."""

    status_code = 503


class LLMNotConfiguredError(LLMError):
    pass


class LLMBusyError(LLMError):
    """The provider's rate limit was hit (free tier). Retry after a short wait."""


class LLMBadOutputError(LLMError):
    """The model kept answering in the wrong shape after the repair attempts."""

    status_code = 502


@dataclass(frozen=True)
class LLMResult[T: BaseModel]:
    value: T
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    attempts: int


class LLMProvider(Protocol):
    name: str
    model: str

    def complete_structured[T: BaseModel](
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        prompt_version: str,
    ) -> LLMResult[T]: ...


def load_prompt(name: str) -> str:
    """Prompts are versioned files, e.g. `jd_analyzer_v1` -> prompts/jd_analyzer_v1.md."""
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


# Keywords that strict structured-output modes reject or ignore. Limits are
# enforced afterwards by Pydantic and the agent's own clean-up code instead.
_DROP_KEYS = {
    "title", "default", "description", "maxLength", "minLength", "maxItems", "minItems",
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "format", "pattern",
}  # fmt: skip


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic schema -> strict JSON schema: refs inlined, every field required,
    no extra keys. Optional fields stay nullable, so "required" only means
    "always present", which strict mode needs."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
        out = {k: walk(v) for k, v in node.items() if k not in _DROP_KEYS}
        if "properties" in node:  # field names are data: a field may be called "title"
            out["properties"] = {k: walk(v) for k, v in node["properties"].items()}
        if out.get("type") == "object" and "properties" in out:
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out

    return walk(raw)


@lru_cache
def _provider(name: str, model: str, key: str | None) -> LLMProvider:
    if name == "groq":
        if not key:
            raise LLMNotConfiguredError(
                "The AI key is not set. Add GROQ_API_KEY to .env (free at console.groq.com) "
                "and restart the backend."
            )
        from app.llm.groq_provider import GroqProvider

        return GroqProvider(api_key=key, model=model)
    raise LLMNotConfiguredError(f"LLM_PROVIDER={name} is not available yet. Use LLM_PROVIDER=groq.")


def get_llm() -> LLMProvider:
    """FastAPI dependency. Tests override it with a fake provider."""
    from app.core.config import get_settings

    s = get_settings()
    key = s.groq_api_key.get_secret_value() if s.groq_api_key else None
    return _provider(s.llm_provider, s.llm_model, key)
