import pytest

from app.core.settings import Settings


@pytest.fixture
def settings() -> Settings:
    """Hermetic settings: never reads a developer .env file."""
    return Settings(  # pyright: ignore[reportCallIssue]
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        agent_model="test",
        jwt_secret_key="test-jwt-secret",  # pyright: ignore[reportArgumentType]
        postgres_password="test-db-password",  # pyright: ignore[reportArgumentType]
    )
