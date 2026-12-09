"""Providers and cost, without a model or the network.

Acceptance (Phase 5): the hosted provider refuses to start without CITEFLOW_ALLOW_HOSTED=true.
"""

import json
import sqlite3
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest

from citeflow.config import Settings
from citeflow.db.repository import add_step, create_task, start_run
from citeflow.models import Provider, StepKind
from citeflow.providers import make_provider
from citeflow.providers.base import HostedNotAllowed, ModelReply, ProviderError, ToolCall, ToolSpec
from citeflow.providers.fake import FakeProvider
from citeflow.providers.hosted import MAX_TOKENS, AnthropicProvider, to_anthropic, to_param
from citeflow.providers.ollama import NUM_CTX, OllamaProvider, from_ollama
from citeflow.traces.cost import PRICES, Price, cost_microusd, spent_microusd

TOOLS = [ToolSpec("read_email", "Read one email.", {"type": "object", "properties": {}})]
CONVERSATION: list[dict[str, Any]] = [
    {"role": "user", "content": "task"},
    {
        "role": "assistant",
        "content": "Reading.",
        "tool_calls": [
            ToolCall("t1", "read_email", {"email_id": "msg-0001"}),
            ToolCall("t2", "read_invoice", {"attachment_id": "att-0001"}),
        ],
        "raw": None,
    },
    {"role": "tool", "tool_call_id": "t1", "name": "read_email", "content": "a", "is_error": False},
    {
        "role": "tool",
        "tool_call_id": "t2",
        "name": "read_invoice",
        "content": "b",
        "is_error": True,
    },
]


def hosted(**values: Any) -> Settings:
    return Settings.model_validate(
        {"CITEFLOW_PROVIDER": "ollama", "CITEFLOW_ANTHROPIC_MODEL": "claude-sonnet-5-5", **values}
    )


# The hosted switch


def test_hosted_provider_refuses_to_start_without_the_switch() -> None:
    with pytest.raises(HostedNotAllowed, match="CITEFLOW_ALLOW_HOSTED=true"):
        AnthropicProvider(hosted(), client=object())


def test_make_provider_never_builds_the_hosted_provider_without_the_switch() -> None:
    settings = hosted().model_copy(update={"provider": "anthropic"})  # skips the settings check
    with pytest.raises(HostedNotAllowed):
        make_provider(settings)


def test_hosted_provider_needs_a_priced_model() -> None:
    with pytest.raises(ValueError, match="price"):
        AnthropicProvider(
            hosted(CITEFLOW_ALLOW_HOSTED="true", CITEFLOW_ANTHROPIC_MODEL="claude-unknown"),
            client=object(),
        )


def test_make_provider_defaults_to_the_local_model() -> None:
    provider = make_provider(hosted())
    assert isinstance(provider, OllamaProvider) and not provider.hosted


# Anthropic: conversion, tokens and cost


class StubMessages:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return self.response


class Block(SimpleNamespace):
    def model_dump(self, **_: Any) -> dict[str, Any]:
        return dict(vars(self))


def anthropic_reply(stop_reason: str = "tool_use") -> Any:
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[
            Block(type="thinking", thinking="", signature="sig"),
            Block(type="text", text="Read the invoice."),
            Block(
                type="tool_use",
                id="toolu_1",
                name="read_invoice",
                input={"attachment_id": "att-0001"},
            ),
        ],
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=200,
            cache_read_input_tokens=3000,
            cache_creation_input_tokens=500,
        ),
    )


def test_anthropic_reply_tokens_cost_and_raw_blocks() -> None:
    stub = StubMessages(anthropic_reply())
    provider = AnthropicProvider(
        hosted(CITEFLOW_ALLOW_HOSTED="true"), client=SimpleNamespace(messages=stub)
    )
    reply = provider.complete("system", CONVERSATION, TOOLS)

    assert reply.text == "Read the invoice."
    assert reply.tool_calls == [ToolCall("toolu_1", "read_invoice", {"attachment_id": "att-0001"})]
    assert (reply.input_tokens, reply.output_tokens, reply.cached_tokens) == (1500, 200, 3000)
    # Sonnet 5.5: 1000 x 2 + 200 x 10 + 3000 x 0.10 + 500 x 2.50 = 5550 micro-dollars
    assert reply.cost_microusd == 5550
    assert reply.raw[0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    assert reply.failed is None
    assert stub.kwargs["max_tokens"] == MAX_TOKENS
    assert stub.kwargs["tools"][0]["input_schema"] == TOOLS[0].input_schema


def test_anthropic_refusal_is_kept_with_its_cost() -> None:
    stub = StubMessages(anthropic_reply("refusal"))
    provider = AnthropicProvider(
        hosted(CITEFLOW_ALLOW_HOSTED="true"), client=SimpleNamespace(messages=stub)
    )
    reply = provider.complete("system", CONVERSATION, TOOLS)
    assert reply.failed is not None and "refusal" in reply.failed
    assert reply.cost_microusd > 0


def test_anthropic_messages_group_results_and_replay_raw_content() -> None:
    raw = [{"type": "thinking", "thinking": "", "signature": "s"}]
    messages = to_anthropic([*CONVERSATION[:1], {**CONVERSATION[1], "raw": raw}, *CONVERSATION[2:]])
    assert messages[1] == {"role": "assistant", "content": raw}
    assert messages[2]["role"] == "user"
    assert [b["tool_use_id"] for b in messages[2]["content"]] == ["t1", "t2"]
    assert messages[2]["content"][1]["is_error"] is True


def test_raw_blocks_keep_request_fields_only() -> None:
    assert to_param({"type": "text", "text": "Hi", "citations": [], "extra": 1}) == {
        "type": "text",
        "text": "Hi",
    }
    tool_use = {"type": "tool_use", "id": "t", "name": "n", "input": {}, "caller": {"x": 1}}
    assert to_param(tool_use) == {"type": "tool_use", "id": "t", "name": "n", "input": {}}
    assert to_param({"type": "new_kind", "a": 1}) == {"type": "new_kind", "a": 1}


def test_anthropic_messages_without_raw_content() -> None:
    assistant = to_anthropic(CONVERSATION)[1]
    assert assistant["content"][0] == {"type": "text", "text": "Reading."}
    assert assistant["content"][1]["type"] == "tool_use"


def test_spend_estimate_covers_the_largest_reply() -> None:
    provider = AnthropicProvider(hosted(CITEFLOW_ALLOW_HOSTED="true"), client=object())
    estimate = provider.max_cost_microusd("s" * 3000, CONVERSATION, TOOLS)
    assert estimate >= MAX_TOKENS * PRICES["claude-sonnet-5-5"].output // 1_000_000 + 2500


# Ollama


def ollama(handler: Any) -> OllamaProvider:
    return OllamaProvider(
        "http://ollama.test",
        "qwen3:8b",
        client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )


def show(request: httpx2.Request, capabilities: list[str]) -> httpx2.Response | None:
    if request.url.path == "/api/show":
        return httpx2.Response(200, json={"capabilities": capabilities})
    return None


def test_ollama_request_and_reply() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        if answer := show(request, ["completion", "tools", "thinking"]):
            return answer
        seen.update(json.loads(request.content))
        return httpx2.Response(
            200,
            json={
                "message": {
                    "content": "Next the invoice.",
                    "thinking": "private",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "read_invoice",
                                "arguments": '{"attachment_id": "att-0001"}',
                            }
                        }
                    ],
                },
                "prompt_eval_count": 900,
                "eval_count": 40,
            },
        )

    reply = ollama(handler).complete("system", CONVERSATION, TOOLS)
    assert reply == ModelReply(
        text="Next the invoice.",
        tool_calls=[ToolCall("call_0", "read_invoice", {"attachment_id": "att-0001"})],
        input_tokens=900,
        output_tokens=40,
        thinking="private",
    )
    assert seen["options"]["num_ctx"] == NUM_CTX and seen["stream"] is False
    assert seen["think"] is True
    assert seen["messages"][0] == {"role": "system", "content": "system"}
    assert seen["messages"][3] == {"role": "tool", "tool_name": "read_email", "content": "a"}
    assert seen["tools"][0]["function"]["name"] == "read_email"


def test_ollama_sends_think_only_to_a_thinking_model() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        if answer := show(request, ["completion", "tools"]):
            return answer
        seen.update(json.loads(request.content))
        return httpx2.Response(200, json={"message": {"content": "ok"}})

    ollama(handler).complete("system", CONVERSATION, TOOLS)
    assert "think" not in seen


def test_ollama_refuses_a_conversation_longer_than_its_context() -> None:
    long = [{"role": "user", "content": "x" * (NUM_CTX * 3)}]
    provider = ollama(lambda request: httpx2.Response(500))
    with pytest.raises(ProviderError, match="context"):
        provider.complete("system", long, TOOLS)


def test_ollama_reply_cut_at_the_context_size_is_unusable() -> None:
    reply = from_ollama({"message": {"content": "half"}, "done_reason": "length"})
    assert reply.failed is not None


def test_ollama_errors_are_provider_errors() -> None:
    provider = ollama(lambda request: httpx2.Response(500, text="boom"))
    with pytest.raises(ProviderError, match="HTTP 500"):
        provider.complete("system", CONVERSATION, TOOLS)


def test_fake_provider_without_replies_fails() -> None:
    with pytest.raises(ProviderError):
        FakeProvider([]).complete("system", [], TOOLS)


# Cost


def test_cost_rounds_up() -> None:
    price = Price(input=100_000, output=500_000, cache_read=10_000)
    assert cost_microusd(price, input_tokens=1, output_tokens=0) == 1
    assert cost_microusd(price, input_tokens=10, output_tokens=2) == 2
    assert cost_microusd(price, input_tokens=0, output_tokens=0) == 0


def test_spend_sums_hosted_steps_by_time(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO emails (id, from_name, from_address, to_address, subject, body, received_at)"
        " VALUES ('e1', 'A', 'a@example.com', 'b@example.com', 's', 'b',"
        " '2026-12-01T00:00:00.000Z')"
    )
    hosted_run = start_run(
        conn, create_task(conn, "e1"), Provider.ANTHROPIC, "claude-sonnet-5-5", "agent-v1"
    )
    add_step(conn, hosted_run, StepKind.MODEL_CALL, cost_microusd=1234)
    assert spent_microusd(conn) == 1234
    assert spent_microusd(conn, "2999-01-01T00:00:00.000Z") == 0
