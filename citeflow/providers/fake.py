"""FakeProvider: replays a scripted list of replies. Unit tests use it (no model, no network)."""

import copy

from citeflow.models import Provider
from citeflow.providers.base import Message, ModelReply, ProviderError, ToolSpec


class FakeProvider:
    name = Provider.FAKE
    model: str | None = None
    hosted = False

    def __init__(self, script: list[ModelReply | BaseException]) -> None:
        self.script = list(script)
        self.calls: list[list[Message]] = []  # the conversation sent on each call

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> ModelReply:
        self.calls.append(copy.deepcopy(messages))
        if not self.script:
            raise ProviderError("The fake script has no more replies.")
        reply = self.script.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply

    def max_cost_microusd(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> int:
        return 0
