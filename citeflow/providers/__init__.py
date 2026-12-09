"""Model providers: FakeProvider, OllamaProvider and AnthropicProvider (docs/TRD.md section 7)."""

from citeflow.config import Settings
from citeflow.providers.base import ModelProvider


def make_provider(settings: Settings) -> ModelProvider:
    """The provider that CITEFLOW_PROVIDER names. The fake provider is for tests only."""
    if settings.provider == "ollama":
        from citeflow.providers.ollama import OllamaProvider

        return OllamaProvider(settings.ollama_url, settings.ollama_model)
    if settings.provider == "anthropic":
        from citeflow.providers.hosted import AnthropicProvider

        return AnthropicProvider(settings)
    raise ValueError("CITEFLOW_PROVIDER=fake is for tests; give FakeProvider a script.")
