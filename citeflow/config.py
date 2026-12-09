"""Settings read from environment variables (and a local .env file). See docs/TRD.md section 9.

Only the settings that exist so far are here; each phase adds the ones it uses.
"""

from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    db_path: Path = Field(default=Path("data/citeflow.db"), validation_alias="CITEFLOW_DB_PATH")
    provider: Literal["ollama", "anthropic", "fake"] = Field(
        default="ollama", validation_alias="CITEFLOW_PROVIDER"
    )
    ollama_url: str = Field(
        default="http://127.0.0.1:11434", validation_alias="CITEFLOW_OLLAMA_URL"
    )
    ollama_model: str = Field(default="qwen3:8b", validation_alias="CITEFLOW_OLLAMA_MODEL")
    allow_hosted: bool = Field(default=False, validation_alias="CITEFLOW_ALLOW_HOSTED")
    # Chosen after the first evaluation (PRD open question 2), so there is no default.
    anthropic_model: str | None = Field(default=None, validation_alias="CITEFLOW_ANTHROPIC_MODEL")
    # Optional: without it the Anthropic SDK uses its own credentials (`ant auth login`).
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    spend_limit_daily_usd: Decimal = Field(
        default=Decimal("1.00"), ge=0, validation_alias="CITEFLOW_SPEND_LIMIT_DAILY_USD"
    )
    spend_limit_total_usd: Decimal = Field(
        default=Decimal("10.00"), ge=0, validation_alias="CITEFLOW_SPEND_LIMIT_TOTAL_USD"
    )
    max_steps: int = Field(default=20, ge=1, validation_alias="CITEFLOW_MAX_STEPS")
    max_tokens: int = Field(default=300_000, ge=1, validation_alias="CITEFLOW_MAX_TOKENS")
    max_seconds: int = Field(default=900, ge=1, validation_alias="CITEFLOW_MAX_SECONDS")
    # Signs the session cookie. Without it (local only) a random key is made at each start, so
    # sessions end when the API restarts.
    session_secret: SecretStr | None = Field(
        default=None, min_length=32, validation_alias="CITEFLOW_SESSION_SECRET"
    )
    deployed: bool = Field(default=False, validation_alias="CITEFLOW_DEPLOYED")

    @field_validator("ollama_url")
    @classmethod
    def http_only(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("CITEFLOW_OLLAMA_URL must start with http:// or https://")
        return value.rstrip("/")

    @model_validator(mode="after")
    def hosted_is_opt_in(self) -> "Settings":
        if self.provider == "anthropic" and not self.allow_hosted:
            raise ValueError(
                "CITEFLOW_PROVIDER=anthropic requires CITEFLOW_ALLOW_HOSTED=true. "
                "The hosted model sends email and invoice text to a third party and is off "
                "by default."
            )
        if self.deployed and self.session_secret is None:
            raise ValueError("CITEFLOW_DEPLOYED=true needs CITEFLOW_SESSION_SECRET.")
        if self.provider == "anthropic" and not self.anthropic_model:
            raise ValueError("CITEFLOW_PROVIDER=anthropic needs CITEFLOW_ANTHROPIC_MODEL.")
        return self

    @property
    def model(self) -> str | None:
        """The model id of the selected provider; None for the fake provider."""
        return {"ollama": self.ollama_model, "anthropic": self.anthropic_model}.get(self.provider)
