# Proposal: model-providers

## Why

Today only `anthropic:<id>` is wired and only the Anthropic extra is installed, so the owner cannot run
manual tests with the models they actually use (OrcaRouter, an OpenAI-compatible router that serves
models of every family), and a fork without an Anthropic key cannot run the agent at all. The kit is
local and bring-your-own-key (ADR 0007): the model must be a `.env` choice with no code edits, with as
few dependencies as possible.

## What Changes

- One real provider: an OpenAI-compatible endpoint. `AGENT_MODEL=openai-compatible:<id>`, with
  `OPENAI_COMPATIBLE_BASE_URL` (required) and `OPENAI_COMPATIBLE_API_KEY` (required by remote routers,
  optional for a local Ollama/vLLM), using Chat Completions. The reference setup is OrcaRouter:
  base URL `https://api.orcarouter.ai/v1`, key `sk-orca-…`, model ids `vendor/model`
  (e.g. `openai/gpt-4o-mini`, `anthropic/claude-sonnet-4.6`; the live list is `GET /v1/models`).
  Credentials come from `Settings`, never from the process environment.
- `test` keeps the deterministic offline model. Any other prefix (including the former `anthropic:`),
  an empty model id, a missing key or a missing base URL fails the run with `agent_not_configured`,
  refunded, and a message naming the missing variable. The pass-through of unknown prefixes to Pydantic
  AI is removed.
- The Anthropic-only wiring goes away: `anthropic:` branch, `ANTHROPIC_API_KEY`, the `anthropic`
  extra. Claude models stay reachable through the router (`anthropic/claude-…` ids).
- Structured output adapts to the model: Pydantic AI's model profile says whether the model supports
  JSON-schema (native) output; if it does the agents use native output, otherwise prompted output.
  No new setting. Grounding checks and retries are unchanged.
- `AGENT_EFFORT` becomes the unified thinking setting (ignored by models without one). One fixed model
  per run, no routing or fallback.
- The `openai` Pydantic AI extra replaces `anthropic`. Only `agents/model_factory.py` knows it.
- ADR 0008 supersedes ADR 0002: a single OpenAI-compatible provider, user-chosen endpoints versus the
  excluded gateways, reproducibility of evaluations.
- README "Choose your model" with the OrcaRouter `.env` example and a local Ollama example; change
  order and roadmap updated (README, CLAUDE.md, `docs/development-workflow.md`).

Out of scope: native Anthropic/OpenAI/Google providers, automatic routing, fallback chains or per-agent
models, Bedrock/Vertex/Azure, the Pydantic AI Gateway or a LiteLLM container, a UI to pick the model,
evaluations (`evaluations-and-observability`), any real model call in tests or CI.

Depends on: `tailored-summary`.

## Capabilities

### New Capabilities
- `model-providers`: model selection from configuration through one OpenAI-compatible endpoint,
  credentials and endpoint from settings, not-configured errors, structured-output mode per model,
  effort, offline model, no real calls in tests.

### Modified Capabilities
None (screening and tailoring behaviour is unchanged; only the model behind them varies).

## Impact

Backend: `app/agents/model_factory.py`, `app/agents/run_errors.py`, `app/agents/screening/agent.py`,
`runner.py`, `tailoring/agent.py`, `tailoring/runner.py`, `definition.py`, `app/core/settings.py`
(new fields, `anthropic_api_key` removed, new `agent_model` and `eval_judge_model` defaults),
`pyproject.toml` + `uv.lock`, `.env.example`, tests that import Anthropic classes. No migration, no
frontend change. Docs: ADR 0008, ADR index, README, CLAUDE.md, `docs/architecture.md`,
`docs/development-workflow.md`, `.claude/skills/LIBRARY_SKILLS_VENDORED.md`.
