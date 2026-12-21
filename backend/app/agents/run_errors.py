"""Maps Pydantic AI run failures to the stable `AgentExecutionError` codes shared by all runners."""

from collections.abc import Generator
from contextlib import contextmanager

from pydantic_ai import UnexpectedModelBehavior
from pydantic_ai.exceptions import (
    AgentRunError,
    ContentFilterError,
    ModelAPIError,
    UsageLimitExceeded,
    UserError,
)

from app.agents.registry import AgentExecutionError

PROVIDER_MESSAGE = "The model provider returned an error."
REFUSED_MESSAGE = "The model refused the request."
NOT_CONFIGURED_MESSAGE = "The configured model cannot be used for this run."


@contextmanager
def mapped_run_errors(*, timeout_message: str, invalid_message: str) -> Generator[None]:
    """Translate any Pydantic AI run failure inside the block into an `AgentExecutionError`."""
    try:
        yield
    except TimeoutError as exc:
        raise AgentExecutionError("agent_timeout", timeout_message) from exc
    except ContentFilterError as exc:
        raise AgentExecutionError("agent_refused", REFUSED_MESSAGE) from exc
    except UserError as exc:  # includes ModelFeatureUnsupportedError (also a ModelAPIError)
        raise AgentExecutionError("agent_not_configured", NOT_CONFIGURED_MESSAGE) from exc
    except ModelAPIError as exc:
        raise AgentExecutionError("agent_provider_error", PROVIDER_MESSAGE) from exc
    except (UnexpectedModelBehavior, UsageLimitExceeded) as exc:
        raise AgentExecutionError("agent_output_invalid", invalid_message) from exc
    except AgentRunError as exc:  # any other run failure (e.g. concurrency limit)
        raise AgentExecutionError("agent_provider_error", PROVIDER_MESSAGE) from exc
