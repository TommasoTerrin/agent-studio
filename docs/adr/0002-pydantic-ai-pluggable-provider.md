# ADR 0002 — Pydantic AI with a pluggable model provider (Anthropic as v1 default)

- Status: Superseded by [0008](0008-model-providers.md)
- Date: 2026-12-03

## Context

The Prospect Generator needs reliable structured output, validation with retries,
deterministic tests without network calls, evaluation tooling and tracing. The
model provider may change over time (official Anthropic API today; possibly Bedrock,
Vertex, another vendor, or a LiteLLM proxy later).

## Decision

- Use **Pydantic AI (v2)** as the only agent framework, **Pydantic Evals** for
  evaluations and **Logfire** for tracing (ADR-independent details in `docs/architecture.md`).
- The model is configured by a single setting, `AGENT_MODEL`, in Pydantic AI's
  `"<provider>:<model>"` form. **v1 default: `anthropic:claude-opus-5-5`** via
  Pydantic AI's native Anthropic integration.
- A single module, `agents/model_factory.py`, turns settings into a model object and
  provider-specific model settings (e.g. Anthropic effort). No other module imports a
  provider SDK. Agents, prompts, schemas and tests are provider-neutral.
- Structured output uses `NativeOutput` (provider JSON-schema output; on Anthropic
  this is `output_config.format`). Newer Claude models reject forced `tool_choice`,
  so tool-forced output is avoided. The factory may fall back to `PromptedOutput` for
  providers without native JSON-schema output.
- `AGENT_MODEL=test` selects a deterministic offline model (Pydantic AI `FunctionModel`)
  for E2E tests and local demos; it is refused when `ENVIRONMENT=production`.
- Unit/integration tests use `TestModel`/`FunctionModel` with
  `models.ALLOW_MODEL_REQUESTS = False`.

## Alternatives considered

- **LiteLLM**: Pydantic AI's LiteLLM support is a *proxy* integration (OpenAI-compatible
  HTTP to a LiteLLM server), not an in-process SDK. It would add a container and a hop
  for no current benefit. Remains a drop-in option later via `AGENT_MODEL` + provider config.
- **Direct Anthropic SDK**: more control, but we would rebuild output validation/retries,
  test models and eval integration that Pydantic AI already provides.
- **LangChain/LangGraph**: heavier abstraction, no need for graph orchestration.
- **Pydantic AI `VercelAIAdapter.dispatch_request`** for the chat endpoint: ties the run
  to the HTTP request (client disconnect cancels it) and converts callback errors into
  stream chunks, which conflicts with guaranteed refunds. We use Pydantic AI for the run
  and our own thin UI-message-stream encoder (ADR 0005).

## Consequences

- Switching provider is a configuration + dependency-extra change, recorded by a new
  ADR superseding this one if the default changes.
- Provider-specific features (effort, caching) are confined to the factory and must be
  optional.
