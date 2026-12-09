"""AnthropicProvider: the hosted model through the Anthropic SDK.

It refuses to start unless CITEFLOW_ALLOW_HOSTED=true, because it sends email and invoice text to
a third party. It records input, output and cached tokens and the cost of each call; the loop
checks the spending limit before each call (docs/TRD.md sections 7 and 9).
"""

from typing import Any

import anthropic

from citeflow.config import Settings
from citeflow.models import Provider
from citeflow.providers.base import (
    HostedNotAllowed,
    Message,
    ModelReply,
    ProviderError,
    ToolCall,
    ToolSpec,
)
from citeflow.traces.cost import PRICES, cost_microusd

# Enough for adaptive thinking plus a tool call; the spending check counts all of it.
MAX_TOKENS = 8_000
CHARS_PER_TOKEN = 3  # low on purpose: the spend estimate must not be under the real cost


# The request fields of each reply block. Responses can carry output-only fields, which a
# request refuses; a block of any other type is kept whole.
_PARAM_FIELDS = {
    "text": ("type", "text"),
    "tool_use": ("type", "id", "name", "input"),
    "thinking": ("type", "thinking", "signature"),
    "redacted_thinking": ("type", "data"),
}


def to_param(block: dict[str, Any]) -> dict[str, Any]:
    fields = _PARAM_FIELDS.get(block.get("type", ""))
    return {k: block[k] for k in fields if k in block} if fields else block


def to_anthropic(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "assistant":
            content = m.get("raw") or [
                *([{"type": "text", "text": m["content"]}] if m["content"] else []),
                *(
                    {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                    for c in m["tool_calls"]
                ),
            ]
            out.append({"role": "assistant", "content": content})
        elif m["role"] == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": m["tool_call_id"],
                "content": m["content"],
                "is_error": m["is_error"],
            }
            last = out[-1] if out else None
            if last and last["role"] == "user" and isinstance(last["content"], list):
                last["content"].append(block)  # all results of one turn in one message
            else:
                out.append({"role": "user", "content": [block]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


class AnthropicProvider:
    name = Provider.ANTHROPIC
    hosted = True

    def __init__(self, settings: Settings, client: Any = None) -> None:
        if not settings.allow_hosted:
            raise HostedNotAllowed(
                "The hosted provider needs CITEFLOW_ALLOW_HOSTED=true. It sends email and "
                "invoice text to a third party and is off by default."
            )
        model = settings.anthropic_model
        if not model or model not in PRICES:
            raise ValueError(
                "CITEFLOW_ANTHROPIC_MODEL must be one of: "
                + ", ".join(sorted(PRICES))
                + ". The spending limit needs the model's price."
            )
        self.model: str | None = model
        self.price = PRICES[model]
        key = settings.anthropic_api_key
        self.client: Any = client or anthropic.Anthropic(
            api_key=key.get_secret_value() if key else None
        )

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> ModelReply:
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=to_anthropic(messages),
                tools=[
                    {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                    for t in tools
                ],
                cache_control={"type": "ephemeral"},
            )
        except anthropic.APIStatusError as error:
            raise ProviderError(f"Anthropic answered HTTP {error.status_code}.") from None
        except anthropic.APIError as error:
            raise ProviderError(f"Anthropic call failed: {type(error).__name__}.") from None

        usage = response.usage
        cache_read = usage.cache_read_input_tokens or 0
        cache_write = usage.cache_creation_input_tokens or 0
        blocks = list(response.content)
        return ModelReply(
            text=" ".join(b.text for b in blocks if b.type == "text").strip(),
            tool_calls=[
                ToolCall(id=b.id, name=b.name, arguments=b.input)
                for b in blocks
                if b.type == "tool_use"
            ],
            input_tokens=usage.input_tokens + cache_write,
            output_tokens=usage.output_tokens,
            cached_tokens=cache_read,
            cost_microusd=cost_microusd(
                self.price,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read=cache_read,
                cache_write=cache_write,
            ),
            raw=[to_param(b.model_dump(mode="json", exclude_none=True)) for b in blocks],
            failed=(
                f"Anthropic stopped with {response.stop_reason}."
                if response.stop_reason in ("refusal", "max_tokens")
                else None
            ),
        )

    def max_cost_microusd(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> int:
        chars = len(system) + len(repr(messages)) + len(repr(tools))
        return cost_microusd(
            self.price,
            input_tokens=0,
            output_tokens=MAX_TOKENS,
            cache_write=chars // CHARS_PER_TOKEN + 1,
        )
