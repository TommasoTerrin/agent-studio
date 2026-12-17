# Proposal: model-providers

## Why

Today only `anthropic:<id>` is wired explicitly and only the Anthropic extra is installed, so the
owner cannot run manual tests with the models they actually use (an OpenAI-compatible router), and a
fork without an Anthropic key cannot run the agent at all. The kit is local and bring-your-own-key
(ADR 0007): the model must be a `.env` choice across the common provider families, with no code edits.

## What Changes

- `AGENT_MODEL` accepts four explicit forms, each with its own key read from `Settings` and passed to
  the provider (never from the process environment):
  - `anthropic:<id>` (unchanged), `ANTHROPIC_API_KEY`;
  - `openai:<id>`, `OPENAI_API_KEY`, using OpenAI's Responses API;
  - `google:<id>` (Gemini API), `GOOGLE_API_KEY`;
  - `openai-compatible:<id>` for any OpenAI-compatible endpoint (OrcaRouter, OpenRouter, LiteLLM,
    Ollama, vLLM…), `OPENAI_COMPATIBLE_BASE_URL` (required) and `OPENAI_COMPATIBLE_API_KEY`
    (optional, e.g. local Ollama), using Chat Completions. The OpenAI key is never sent there.
- `test` keeps the deterministic offline model. Any other provider prefix, an empty model id, a
  missing key or a missing base URL fails the run with `agent_not_configured`, refunded, and a message
  naming the missing variable. The pass-through of unknown prefixes to Pydantic AI is removed.
- Structured output adapts to the model: Pydantic AI's model profile says whether the model supports
  JSON-schema (native) output; if it does the agents use native output, otherwise prompted output.
  No new setting. Grounding checks and retries are unchanged.
- `AGENT_EFFORT` applies to every provider: Anthropic effort as today, the unified thinking setting
  elsewhere (ignored by models without one). One fixed model per run, no routing or fallback.
- The `openai` and `google` Pydantic AI extras are added. Only `agents/model_factory.py` knows them.
- ADR 0008 supersedes ADR 0002: provider choice, user-chosen compatible endpoints versus the excluded
  gateways, profile data sent to third parties, reproducibility of evaluations.
- README "Choose your model provider" with a `.env` example per provider; change order and roadmap
  updated (README, CLAUDE.md, `docs/development-workflow.md`).

Out of scope: automatic routing, fallback chains or per-agent models, Bedrock/Vertex/Azure, the Pydantic
AI Gateway or a LiteLLM container, a UI to pick the model, evaluations (`evaluations-and-observability`),
any real model call in tests or CI.

Depends on: `tailored-summary`.

## Capabilities

### New Capabilities
- `model-providers`: model selection from configuration, per-provider credentials and endpoint,
  not-configured errors, structured-output mode per model, effort, offline model, no real calls in tests.

### Modified Capabilities
None (screening and tailoring behaviour is unchanged; only the model behind them varies).

## Impact

Backend: `app/agents/model_factory.py`, `app/agents/run_errors.py`, `app/agents/screening/agent.py`,
`runner.py`, `tailoring/agent.py`, `tailoring/runner.py`, `definition.py`, `app/core/settings.py`,
`pyproject.toml` + `uv.lock`, `.env.example`. No migration, no frontend change. Docs: ADR 0008, ADR
index, README, CLAUDE.md, `docs/architecture.md`, `docs/development-workflow.md`,
`.claude/skills/LIBRARY_SKILLS_VENDORED.md`.
