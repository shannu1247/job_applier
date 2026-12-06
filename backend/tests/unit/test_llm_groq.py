"""Groq provider with the HTTP layer mocked (respx): success, repair, errors, logging."""

import json
import logging

import groq
import httpx
import pytest
import respx
from pydantic import BaseModel

from app.llm import base
from app.llm.base import (
    LLMBadOutputError,
    LLMBusyError,
    LLMError,
    LLMNotConfiguredError,
    strict_json_schema,
)
from app.llm.groq_provider import GroqProvider
from app.schemas.job import JDExtraction

URL = "https://api.groq.com/openai/v1/chat/completions"
SECRET_TEXT = "Top secret job text about Zyxwv"


class Pet(BaseModel):
    title: str
    age: int | None


def completion(content: str) -> httpx.Response:
    return httpx.Response(200, json={
        "id": "c1", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
    })  # fmt: skip


@pytest.fixture
def provider():
    client = groq.Groq(api_key="gsk_test", max_retries=0, http_client=httpx.Client())
    return GroqProvider(api_key="gsk_test", model="openai/gpt-oss-120b", client=client)


def ask(provider):
    return provider.complete_structured(system="sys", user=SECRET_TEXT, schema=Pet,
                                        prompt_version="pet_v1")  # fmt: skip


@respx.mock
def test_success_sends_strict_schema(provider):
    route = respx.post(URL).mock(return_value=completion('{"title": "Rex", "age": 3}'))
    r = ask(provider)
    assert r.value == Pet(title="Rex", age=3)
    assert (r.attempts, r.prompt_tokens, r.completion_tokens) == (1, 7, 3)
    sent = json.loads(route.calls[0].request.content)
    fmt = sent["response_format"]["json_schema"]
    assert fmt["strict"] is True and fmt["name"] == "Pet"
    assert sent["temperature"] == 0 and sent["model"] == "openai/gpt-oss-120b"


@respx.mock
def test_bad_answer_is_repaired(provider):
    route = respx.post(URL).mock(side_effect=[
        completion("not json"), completion('{"title": "Rex", "age": "old"}'),
        completion('{"title": "Rex", "age": null}'),
    ])  # fmt: skip
    r = ask(provider)
    assert r.value.age is None and r.attempts == 3 and r.prompt_tokens == 21
    last = json.loads(route.calls[2].request.content)["messages"]
    assert last[-1]["role"] == "user" and "not valid" in last[-1]["content"]
    assert "age" in last[-1]["content"]  # the model is told what was wrong


@respx.mock
def test_gives_up_after_two_repairs(provider):
    route = respx.post(URL).mock(return_value=completion("{}"))
    with pytest.raises(LLMBadOutputError):
        ask(provider)
    assert route.call_count == 3


@respx.mock
def test_server_side_schema_failure_is_retried(provider):
    fail = httpx.Response(400, json={"error": {"message": "x", "code": "json_validate_failed"}})
    respx.post(URL).mock(side_effect=[fail, completion('{"title": "Rex", "age": 1}')])
    assert ask(provider).attempts == 2


@respx.mock
def test_rate_limit_becomes_busy_with_wait_time(provider):
    respx.post(URL).mock(
        return_value=httpx.Response(
            429, headers={"retry-after": "12"}, json={"error": {"message": "rate limit"}}
        )
    )
    with pytest.raises(LLMBusyError) as e:
        ask(provider)
    assert e.value.extra["retry_after_seconds"] == 12
    assert e.value.status_code == 503


@respx.mock
def test_bad_key(provider):
    respx.post(URL).mock(return_value=httpx.Response(401, json={"error": {"message": "no"}}))
    with pytest.raises(LLMNotConfiguredError, match="GROQ_API_KEY"):
        ask(provider)


@respx.mock
def test_timeout_and_server_error(provider):
    respx.post(URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(LLMError, match="Could not reach"):
        ask(provider)
    respx.post(URL).mock(return_value=httpx.Response(500, json={"error": {"message": "x"}}))
    with pytest.raises(LLMError, match="had an error"):
        ask(provider)


@respx.mock
def test_logs_numbers_but_never_text(provider, caplog):
    respx.post(URL).mock(return_value=completion('{"title": "Zyxwv the dog", "age": 3}'))
    with caplog.at_level(logging.INFO, logger="app.llm.groq_provider"):
        ask(provider)
    [rec] = [r for r in caplog.records if r.getMessage() == "llm call"]
    assert rec.outcome == "ok" and rec.prompt_version == "pet_v1" and rec.prompt_tokens == 7
    assert "Zyxwv" not in json.dumps({k: str(v) for k, v in vars(rec).items()})


def test_strict_schema_keeps_a_field_named_title():
    s = strict_json_schema(Pet)
    assert set(s["properties"]) == {"title", "age"}
    assert s["required"] == ["title", "age"] and s["additionalProperties"] is False
    assert "title" not in s["properties"]["title"]  # metadata dropped, field kept


def test_strict_schema_inlines_enums():
    s = strict_json_schema(JDExtraction)
    assert "$defs" not in json.dumps(s) and "$ref" not in json.dumps(s)
    assert s["properties"]["job_type"]["enum"][0] == "internship"
    assert s["required"] == list(JDExtraction.model_fields)


def test_missing_key_or_unknown_provider_explains_fix():
    base._provider.cache_clear()
    with pytest.raises(LLMNotConfiguredError, match="GROQ_API_KEY"):
        base._provider("groq", "m", None)
    with pytest.raises(LLMNotConfiguredError, match="LLM_PROVIDER=groq"):
        base._provider("anthropic", "m", "k")
