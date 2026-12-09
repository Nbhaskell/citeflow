"""OllamaProvider: a local model through the Ollama chat API, with tool calling. Costs nothing."""

import contextlib
import json
from typing import Any

import httpx2

from citeflow.models import Provider
from citeflow.providers.base import Message, ModelReply, ProviderError, ToolCall, ToolSpec

# Ollama's default context is too short for the tool list plus an invoice, and it cuts the
# prompt silently. qwen3:8b takes 32K tokens.
NUM_CTX = 32_768
TIMEOUT_S = 600.0
CHARS_PER_TOKEN = 3  # low on purpose, so a prompt near the context size is refused, not cut
REPLY_ROOM = 4_096  # context kept free for the reply and its reasoning


def to_ollama(system: str, messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            out.append(
                {
                    "role": "assistant",
                    "content": m["content"],
                    "tool_calls": [
                        {"function": {"name": c.name, "arguments": c.arguments}}
                        for c in m["tool_calls"]
                    ],
                }
            )
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_name": m["name"], "content": m["content"]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


def from_ollama(body: dict[str, Any]) -> ModelReply:
    message = body.get("message") or {}
    calls = []
    for n, call in enumerate(message.get("tool_calls") or []):
        function = call.get("function") or {}
        arguments = function.get("arguments")
        if isinstance(arguments, str):  # some models send the arguments as a JSON string
            with contextlib.suppress(ValueError):  # left as a string, the loop refuses it
                arguments = json.loads(arguments)
        calls.append(
            ToolCall(
                id=str(call.get("id") or f"call_{n}"),
                name=str(function.get("name")),
                arguments=arguments,
            )
        )
    return ModelReply(
        text=str(message.get("content") or "").strip(),
        thinking=str(message.get("thinking") or "").strip(),
        tool_calls=calls,
        input_tokens=int(body.get("prompt_eval_count") or 0),
        output_tokens=int(body.get("eval_count") or 0),
        failed="Ollama cut the reply at the context size."
        if body.get("done_reason") == "length"
        else None,
    )


class OllamaProvider:
    name = Provider.OLLAMA
    hosted = False

    def __init__(self, url: str, model: str, client: httpx2.Client | None = None) -> None:
        self.url = url.rstrip("/")
        self.model: str | None = model
        self.client = client or httpx2.Client(timeout=TIMEOUT_S)
        self._thinks: bool | None = None

    def _model_thinks(self) -> bool:
        """Whether the model takes `think` (Ollama refuses it for other models). Asked once."""
        if self._thinks is None:
            response = self.client.post(f"{self.url}/api/show", json={"model": self.model})
            response.raise_for_status()
            self._thinks = "thinking" in (response.json().get("capabilities") or [])
        return self._thinks

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> ModelReply:
        payload = {
            "model": self.model,
            "messages": to_ollama(system, messages),
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ],
            "stream": False,
            "options": {"num_ctx": NUM_CTX},
        }
        if len(json.dumps(payload)) // CHARS_PER_TOKEN >= NUM_CTX - REPLY_ROOM:
            # Ollama would drop the oldest messages, the system prompt first, without an error.
            raise ProviderError("The conversation is longer than the local model's context.")
        try:
            if self._model_thinks():
                payload["think"] = True  # keeps qwen3's reasoning out of the reply text
            response = self.client.post(f"{self.url}/api/chat", json=payload)
            response.raise_for_status()
            return from_ollama(response.json())
        except httpx2.HTTPStatusError as error:
            raise ProviderError(f"Ollama answered HTTP {error.response.status_code}.") from None
        except (httpx2.HTTPError, ValueError) as error:
            raise ProviderError(f"Ollama call failed: {type(error).__name__}.") from None

    def max_cost_microusd(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> int:
        return 0
