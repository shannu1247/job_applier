"""Groq (free tier) provider using strict JSON-schema output.

Flow per call: ask with a strict schema -> parse -> validate with Pydantic.
If the answer is not valid, show the model its error and ask again
(at most 2 repair attempts). Rate limits, timeouts and bad keys become short,
clear messages for the UI.
"""

import json
import logging
import time

import groq
from pydantic import BaseModel, ValidationError

from app.llm.base import (
    LLMBadOutputError,
    LLMBusyError,
    LLMError,
    LLMNotConfiguredError,
    LLMResult,
    strict_json_schema,
)

logger = logging.getLogger(__name__)

MAX_REPAIRS = 2


def _short_error(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:5]
        )
    return str(e)[:300]


class GroqProvider:
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 45.0,
        client: groq.Groq | None = None,
    ) -> None:
        self.model = model
        # One SDK retry for network blips; our own loop handles bad answers.
        self._client = client or groq.Groq(api_key=api_key, timeout=timeout, max_retries=1)

    def complete_structured[T: BaseModel](
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        prompt_version: str,
    ) -> LLMResult[T]:
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": schema.__name__,
                "schema": strict_json_schema(schema),
                "strict": True,
            },
        }
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        started = time.monotonic()
        prompt_tokens = completion_tokens = 0
        last_error = ""

        for attempt in range(1, MAX_REPAIRS + 2):
            content = self._call(messages, response_format, prompt_version)
            if content is None:  # the server rejected the shape of the answer itself
                last_error = "the answer did not match the schema"
                messages.append({"role": "user", "content": _repair_note(last_error)})
                continue
            text, usage = content
            prompt_tokens += usage[0]
            completion_tokens += usage[1]
            try:
                value = schema.model_validate(json.loads(text))
            except (json.JSONDecodeError, ValidationError) as e:
                last_error = _short_error(e)
                messages += [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": _repair_note(last_error)},
                ]
                continue
            latency_ms = int((time.monotonic() - started) * 1000)
            self._log("ok", prompt_version, prompt_tokens, completion_tokens, latency_ms, attempt)
            return LLMResult(value, self.model, prompt_tokens, completion_tokens, latency_ms,
                             attempt)  # fmt: skip

        latency_ms = int((time.monotonic() - started) * 1000)
        self._log("bad_output", prompt_version, prompt_tokens, completion_tokens, latency_ms,
                  MAX_REPAIRS + 1)  # fmt: skip
        raise LLMBadOutputError(
            "The AI answer was not in the expected format, even after retrying. Please try again."
        )

    def _call(
        self, messages: list[dict[str, str]], response_format: dict, prompt_version: str
    ) -> tuple[str, tuple[int, int]] | None:
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                response_format=response_format,  # type: ignore[arg-type]
                temperature=0,
                reasoning_effort="medium",
            )
        except groq.RateLimitError as e:
            wait = _retry_after(e)
            self._log("rate_limited", prompt_version, 0, 0, 0, 0)
            raise LLMBusyError(
                f"The free AI service is busy (rate limit). Try again in about {wait} seconds.",
                retry_after_seconds=wait,
            ) from e
        except groq.AuthenticationError as e:
            raise LLMNotConfiguredError(
                "Groq rejected the API key. Check GROQ_API_KEY in .env."
            ) from e
        except groq.BadRequestError as e:
            # Strict mode: Groq refuses an answer that breaks the schema with this code.
            if "json_validate_failed" in str(e):
                return None
            self._log("bad_request", prompt_version, 0, 0, 0, 0)
            raise LLMError("The AI service refused the request. Please try again.") from e
        except (groq.APITimeoutError, groq.APIConnectionError) as e:
            self._log("unreachable", prompt_version, 0, 0, 0, 0)
            raise LLMError(
                "Could not reach the AI service (timeout or network). Please try again."
            ) from e
        except groq.APIStatusError as e:
            self._log(f"http_{e.status_code}", prompt_version, 0, 0, 0, 0)
            raise LLMError("The AI service had an error. Please try again.") from e

        usage = resp.usage
        tokens = (usage.prompt_tokens, usage.completion_tokens) if usage else (0, 0)
        return resp.choices[0].message.content or "", tokens

    def _log(
        self, outcome: str, prompt_version: str, prompt_tokens: int, completion_tokens: int,
        latency_ms: int, attempts: int,
    ) -> None:  # fmt: skip
        # Never the prompt or the answer: only what is needed to watch cost and health.
        logger.info(
            "llm call",
            extra={
                "provider": self.name,
                "model": self.model,
                "prompt_version": prompt_version,
                "outcome": outcome,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "latency_ms": latency_ms,
                "attempts": attempts,
            },
        )


def _repair_note(error: str) -> str:
    return (
        "Your last answer was not valid: "
        f"{error}. Answer again with only the JSON object, following the schema exactly."
    )


def _retry_after(e: groq.RateLimitError) -> int:
    try:
        return max(1, min(300, int(float(e.response.headers.get("retry-after", "20")))))
    except (TypeError, ValueError):
        return 20
