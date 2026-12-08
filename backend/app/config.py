"""Runtime configuration, read from environment variables.

API keys are only ever read from the environment and never written to the database.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WRAPPED_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    static_dir: Path | None = None  # built React app; served at / when set

    # Default model per pipeline stage (LiteLLM model strings). Editable later in Settings.
    model_tag: str = "anthropic/claude-haiku-5-5"
    model_year: str = "anthropic/claude-sonnet-5-5"
    model_story: str = "anthropic/claude-opus-5-5"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "wrapped.db"


class ProviderEnv(BaseSettings):
    """Provider credentials, read with their standard (unprefixed) names, as LiteLLM does."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str | None = Field(default=None)
    openai_api_key: str | None = Field(default=None)
    ollama_api_base: str | None = Field(default=None)


@lru_cache
def get_config() -> Config:
    return Config()


def get_provider_env() -> ProviderEnv:
    return ProviderEnv()
