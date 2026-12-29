from functools import lru_cache
from typing import Literal, Self
from urllib.parse import quote

from pydantic import Field, SecretStr, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All backend configuration. Every backend variable of `.env.example` is declared here."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    app_base_url: str = "http://localhost:3000"

    # PostgreSQL
    postgres_user: str = "agent_studio"
    postgres_password: SecretStr = Field(min_length=1)
    postgres_db: str = "agent_studio"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    # Authentication
    jwt_secret_key: SecretStr = Field(min_length=1)
    jwt_access_token_ttl_minutes: int = 480
    auth_cookie_secure: bool = False

    # Credits
    credits_initial_grant: int = 10
    credits_screening_group_cost: int = Field(default=1, ge=1)
    credits_tailor_cost: int = Field(default=1, ge=1)
    credits_cv_edit_cost: int = Field(default=1, ge=1)
    credits_workout_draft_cost: int = Field(default=1, ge=1)
    credits_topup_max: int = Field(default=10, ge=1, le=1000)

    # Agent / model provider (credentials only needed when a real model run starts)
    openai_compatible_base_url: str | None = None
    openai_compatible_api_key: SecretStr | None = None
    agent_model: str = "openai-compatible:openai/gpt-4o-mini"
    agent_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    agent_timeout_seconds: int = 240
    screening_max_postings: int = Field(default=6, ge=1, le=30)
    candidate_profile_path: str = "profiles/example.synthetic.yaml"

    # Profile editing
    profile_history_keep: int = Field(default=30, ge=5)

    # Evaluations
    eval_judge_model: str = "openai-compatible:openai/gpt-4o-mini"

    # Artifacts
    artifact_storage_dir: str = "./var/artifacts"

    # Rate limiting
    rate_limit_auth_per_minute: int = 10
    rate_limit_runs_per_minute: int = 5

    # Observability
    logfire_token: SecretStr | None = None
    logfire_service_name: str = "agent-studio-backend"
    logfire_include_content: bool = False

    @computed_field(repr=False)  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        user = quote(self.postgres_user, safe="")
        password = quote(self.postgres_password.get_secret_value(), safe="")
        return (
            f"postgresql+asyncpg://{user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @field_validator("openai_compatible_base_url", mode="before")
    @classmethod
    def _check_compatible_base_url(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("OPENAI_COMPATIBLE_BASE_URL must be an http:// or https:// URL")
        return cleaned

    @model_validator(mode="after")
    def _forbid_test_model_in_production(self) -> Self:
        if self.environment == "production" and self.agent_model == "test":
            raise ValueError("AGENT_MODEL=test is not allowed when ENVIRONMENT=production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]
