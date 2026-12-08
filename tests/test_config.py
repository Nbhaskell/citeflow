from pathlib import Path

import pytest
from pydantic import ValidationError

from citeflow.config import Settings


def make(**env: str) -> Settings:
    """Settings from the given values only: no .env file and no process environment."""
    return Settings(_env_file=None, **env)  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [
        "CITEFLOW_PROVIDER",
        "CITEFLOW_ALLOW_HOSTED",
        "CITEFLOW_OLLAMA_URL",
        "CITEFLOW_OLLAMA_MODEL",
        "CITEFLOW_ANTHROPIC_MODEL",
        "CITEFLOW_DB_PATH",
    ]:
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    s = make()
    assert s.provider == "ollama"
    assert s.allow_hosted is False
    assert s.ollama_url == "http://127.0.0.1:11434"
    assert s.ollama_model == "qwen3:8b"
    assert s.anthropic_model is None
    assert s.db_path == Path("data/citeflow.db")


def test_reads_documented_variable_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CITEFLOW_PROVIDER", "fake")
    monkeypatch.setenv("CITEFLOW_OLLAMA_MODEL", "other:1b")
    s = Settings(_env_file=None)
    assert s.provider == "fake"
    assert s.ollama_model == "other:1b"


def test_empty_values_fall_back_to_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CITEFLOW_OLLAMA_URL", "")
    s = Settings(_env_file=None)
    assert s.ollama_url == "http://127.0.0.1:11434"


def test_hosted_provider_refused_without_switch() -> None:
    with pytest.raises(ValidationError, match="CITEFLOW_ALLOW_HOSTED"):
        make(CITEFLOW_PROVIDER="anthropic", CITEFLOW_ANTHROPIC_MODEL="claude-x")


def test_hosted_provider_needs_a_model() -> None:
    with pytest.raises(ValidationError, match="CITEFLOW_ANTHROPIC_MODEL"):
        make(CITEFLOW_PROVIDER="anthropic", CITEFLOW_ALLOW_HOSTED="true")


def test_hosted_provider_allowed_with_switch_and_model() -> None:
    s = make(
        CITEFLOW_PROVIDER="anthropic",
        CITEFLOW_ALLOW_HOSTED="true",
        CITEFLOW_ANTHROPIC_MODEL="claude-x",
    )
    assert s.provider == "anthropic"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://host", "127.0.0.1:11434"])
def test_ollama_url_must_be_http(url: str) -> None:
    with pytest.raises(ValidationError):
        make(CITEFLOW_OLLAMA_URL=url)


def test_unknown_provider_rejected() -> None:
    with pytest.raises(ValidationError):
        make(CITEFLOW_PROVIDER="other")
