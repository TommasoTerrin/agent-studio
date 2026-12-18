import pytest
from pydantic import ValidationError

from app.core.settings import Settings

pytestmark = pytest.mark.unit

SECRET_JWT = "jwt-secret-value-should-never-appear"
SECRET_DB = "db-password-should-never-appear"


def make(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "jwt_secret_key": SECRET_JWT,
        "postgres_password": SECRET_DB,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # pyright: ignore[reportArgumentType, reportCallIssue]


def test_defaults_and_computed_database_url() -> None:
    s = make(postgres_host="db", postgres_port=5433, postgres_user="u", postgres_db="d")
    assert s.environment == "development"
    assert s.database_url == f"postgresql+asyncpg://u:{SECRET_DB}@db:5433/d"


def test_database_url_escapes_special_characters() -> None:
    s = make(postgres_password="p@ss/word:1")
    assert "p%40ss%2Fword%3A1" in s.database_url


def test_missing_jwt_secret_names_variable_without_leaking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, postgres_password=SECRET_DB)  # pyright: ignore[reportCallIssue]
    message = str(exc.value)
    assert "jwt_secret_key" in message.lower()
    assert SECRET_DB not in message


def test_empty_jwt_secret_is_rejected_by_name() -> None:
    with pytest.raises(ValidationError) as exc:
        make(jwt_secret_key="")
    assert "jwt_secret_key" in str(exc.value).lower()


def test_production_refuses_test_model_without_leaking_secrets() -> None:
    with pytest.raises(ValidationError) as exc:
        make(environment="production", agent_model="test")
    message = str(exc.value)
    assert "AGENT_MODEL" in message
    assert SECRET_JWT not in message
    assert SECRET_DB not in message


def test_test_model_allowed_outside_production() -> None:
    assert make(environment="test", agent_model="test").agent_model == "test"


def test_secret_repr_is_masked() -> None:
    s = make()
    assert SECRET_JWT not in repr(s)
    assert SECRET_DB not in repr(s)


def test_screening_defaults() -> None:
    s = make()
    assert s.credits_screening_group_cost == 1
    assert s.screening_max_postings == 6
    assert s.credits_topup_max == 10


def test_tailor_cost_default_is_1() -> None:
    assert make().credits_tailor_cost == 1


def test_tailor_cost_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        make(credits_tailor_cost=0)


@pytest.mark.parametrize("value", [0, 31])
def test_screening_max_postings_bounds(value: int) -> None:
    with pytest.raises(ValidationError):
        make(screening_max_postings=value)


def test_compatible_settings_default_to_none() -> None:
    s = make()
    assert s.openai_compatible_api_key is None
    assert s.openai_compatible_base_url is None


@pytest.mark.parametrize("base_url", ["ftp://x", "localhost:11434"])
def test_compatible_base_url_must_be_http(base_url: str) -> None:
    with pytest.raises(ValidationError):
        make(openai_compatible_base_url=base_url)


def test_compatible_base_url_accepts_http() -> None:
    s = make(openai_compatible_base_url="http://localhost:11434/v1")
    assert s.openai_compatible_base_url == "http://localhost:11434/v1"


def test_blank_base_url_is_none() -> None:
    assert make(openai_compatible_base_url="   ").openai_compatible_base_url is None
