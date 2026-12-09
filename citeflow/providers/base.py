"""The model provider interface (docs/TRD.md section 7).

A provider takes the system prompt, the conversation and the tool definitions, and returns text,
tool calls and token counts. The conversation is in a neutral form; each provider converts it.

Message shapes:
- `{"role": "user", "content": str}`
- `{"role": "assistant", "content": str, "tool_calls": [ToolCall], "raw": Any}`: `raw` is the
  provider's own reply content, replayed unchanged by the provider that wrote it.
- `{"role": "tool", "tool_call_id": str, "name": str, "content": str, "is_error": bool}`
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from citeflow.models import Provider

Message = dict[str, Any]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Any  # the model's arguments; the loop checks that they are an object


@dataclass(frozen=True)
class ModelReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_microusd: int = 0
    raw: Any = None
    thinking: str = ""  # the model's reasoning, when it sends it apart from the text
    # Set when the call ran (and cost tokens) but its reply cannot be used, such as a refusal.
    failed: str | None = None


class ProviderError(Exception):
    """The model call failed. The message names the kind of failure, never prompt text."""


class HostedNotAllowed(Exception):
    """A hosted provider was asked for while CITEFLOW_ALLOW_HOSTED is not true."""


class ModelProvider(Protocol):
    name: Provider
    model: str | None
    hosted: bool

    def complete(
        self, system: str, messages: list[Message], tools: list[ToolSpec]
    ) -> ModelReply: ...

    def max_cost_microusd(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> int:
        """The most the next call can cost, for the spending limit. 0 for a local model."""
        ...
