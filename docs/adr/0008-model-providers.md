# ADR 0008 — One OpenAI-compatible provider chosen from configuration

- Status: Accepted (supersedes 0002)
- Date: 2026-12-20

## Context

ADR 0002 chose Pydantic AI with a pluggable provider and wired Anthropic as the v1 default: a native
`anthropic:claude-…` integration, Anthropic effort settings and an `ANTHROPIC_API_KEY`. ADR 0007 then
made Agent Studio a local kit where every fork brings its own model and key.

In practice a candidate wants to try whichever model their provider offers — one router serves
OpenAI, Anthropic, Google, DeepSeek, Qwen and open weights behind a single OpenAI-compatible Chat
Completions API. Maintaining one native provider branch per vendor meant one dependency extra, one
credential and one settings shape each, for a project whose only user is the owner.

## Decision

1. **One provider prefix: `openai-compatible`.** `AGENT_MODEL=openai-compatible:<model id>` selects an
   `OpenAIChatModel` pointed at `OPENAI_COMPATIBLE_BASE_URL` with `OPENAI_COMPATIBLE_API_KEY`, through
   Pydantic AI's `OpenAICompatibleProvider`. The model id is whatever the endpoint calls the model
   (`vendor/model` on a router, `llama3.3:70b` on a local server); the value after the first colon is
   passed through untouched. `test` stays the deterministic offline model.
2. **Native providers are dropped.** The Anthropic branch, `anthropic_api_key`, effort wiring and the
   `anthropic` dependency extra are removed. Any other prefix (`anthropic:`, `openai:`, `google:`,
   anything else) is refused with `agent_not_configured`, not passed to Pydantic AI's `infer_model`,
   which reads keys from the process environment. Claude remains available as
   `openai-compatible:anthropic/claude-…` through a router.
3. **Keys only from `Settings`.** Base URL and key are read from settings (`.env`) and passed
   explicitly; a blank key is allowed so a local Ollama or vLLM works, and a remote router rejects the
   missing credential itself. The process environment is never consulted for model credentials —
   Compose injects the whole `.env` into the container, so `OPENAI_API_KEY` in an operator's
   environment must not silently change which account pays.
4. **No gateway of our own.** These are existing project constraints (CLAUDE.md, the chatbot template's
   AI-gateway exclusion): Agent Studio runs and manages no LiteLLM proxy container and no AI gateway,
   adds no container, and does no routing between models. An OpenAI-compatible endpoint the user
   chooses and pays for — OrcaRouter, a local Ollama — is a model endpoint like any other provider;
   the user picks the endpoint and its model string.
5. **Output mode comes from the model profile.** The factory asks Pydantic AI's profile for
   `supports_json_schema_output` and returns a `BuiltModel` carrying `output_mode` (`native` or
   `prompted`); both agents keep a `NativeOutput` and a `PromptedOutput` twin with the same
   instructions, validator and retry counts. Nothing new is configured: a router's model id prefix
   gives Pydantic AI the profile, so models without JSON-schema output get prompted JSON instead of a
   failed request.

What stays from ADR 0002: Pydantic AI as the only agent framework, a single `agents/model_factory.py`
that is the only module importing a provider SDK, provider-neutral agents/prompts/schemas/tests, the
`test` model, `ALLOW_MODEL_REQUESTS = False` in tests, and the rule that provider-specific features
are confined to the factory and optional (`ModelSettings(thinking=AGENT_EFFORT)` is the only one).

## Alternatives considered

- **Native Anthropic + OpenAI + Google integrations** (the three-provider version of this change):
  multiple extras and three credential shapes, each with its own feature matrix, for a local portfolio
  project. One router already serves every family, and a user without a router can still point at a
  local server.
- **Keeping the `infer_model` pass-through** for other prefixes: it resolves credentials from the
  process environment (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) and hides which endpoint and key a run
  used; refused now, with the supported prefixes in the message.
- **A LiteLLM proxy container**: one more service to run, log and version for what the user's own
  endpoint already provides.
- **An `output_mode` setting**: another knob to get wrong; the installed Pydantic AI profiles already
  answer the question per model.
- **Auto/tool output**: ADR 0002's reason stands — tool-forced output is rejected by newer models, and
  the default automatic mode prefers it.

## Consequences

- The documented provider matrix is intentionally minimal: `openai-compatible` and `test`. Adding a
  native provider later is a factory branch, an extra and an ADR note.
- The provider is now a single dependency extra (`pydantic-ai-slim[openai,logfire]`); the image and
  lockfile shrink accordingly.
- A misconfigured provider fails fast with `agent_not_configured` and a refunded run: the message names
  the missing variable, never a key or the base URL.
- Output quality depends on the chosen model: models without JSON-schema output use prompted JSON and
  fail more often; the existing grounding retries and refunds cover the failure.
- Router endpoints are less reproducible than a direct provider: the same model string may be routed
  to different backends, quantised differently, or silently updated. Evaluations therefore record the
  exact `AGENT_MODEL` string and the endpoint host, compare runs only on the same model string, and
  treat router-served results as indicative rather than a fixed benchmark.
- An endpoint may reject a reasoning-effort level (`AGENT_EFFORT`): the run fails as
  `agent_provider_error` and is refunded; the README says to lower the level. No automatic downgrade.
