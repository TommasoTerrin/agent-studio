# Design: model-providers

Context: ADR 0002 (Pydantic AI, one factory knows providers), ADR 0007 (local kit, each fork brings
its own model and key). ADR 0008, written in this change, supersedes 0002. Pydantic AI APIs below
were checked in the installed package (`pydantic-ai-slim` ≥ 2.78) and must be re-checked with the
`building-pydantic-ai-agents` skill and the package source before coding.

OrcaRouter facts (from its public docs, docs.orcarouter.ai): OpenAI SDK base URL
`https://api.orcarouter.ai/v1` (the `/v1` is required), keys `sk-orca-…` sent as
`Authorization: Bearer`, model ids `vendor/model`, list at `GET /v1/models`, Chat Completions with tool
calling and `json_schema` structured output, 429 with `Retry-After` on rate limits (the OpenAI SDK
retries). Not documented: `reasoning_effort` handling, Responses API support, data retention.

## Decisions

### 1. Model string and provider

`AGENT_MODEL` is split on the **first** `:` into provider and model id (ids may contain `/` or `:`,
e.g. `openai-compatible:anthropic/claude-sonnet-4.6`, `openai-compatible:llama3.3:70b`).

| Prefix | Model object | Provider | Credentials (from `Settings`) |
|---|---|---|---|
| `test` | `FunctionModel` (unchanged) | — | — |
| `openai-compatible` | `OpenAIChatModel` | `OpenAICompatibleProvider("openai-compatible", base_url=..., api_key=...)` | `OPENAI_COMPATIBLE_BASE_URL` required, `OPENAI_COMPATIBLE_API_KEY` optional in code |

- The key is optional in the factory so a local Ollama/vLLM works; a remote router rejects a missing
  key itself (`agent_provider_error`, refunded). Keys are always passed explicitly from `Settings`.
  `OpenAICompatibleProvider` never reads `OPENAI_API_KEY` or `OPENAI_BASE_URL` from the process
  environment (Compose injects the whole `.env` into the container); with no key it sends a
  placeholder. This must be verified in the installed package.
- Chat Completions, the API every compatible endpoint implements. The provider derives the model
  profile from the `vendor/model` prefix of the id (anthropic, openai, google, deepseek, qwen, llama,
  mistral…), so features are not guessed.
- Any other prefix (including `anthropic:`, `openai:`, `google:`) is refused (`agent_not_configured`,
  message lists the supported prefixes). The `infer_model` pass-through is removed: it read keys from
  the process environment, which ADR 0008 forbids.
- Empty model id, blank key (`SecretStr("")`) and blank base URL count as missing. Messages name the
  variable (`OPENAI_COMPATIBLE_BASE_URL is not set for openai-compatible models.`) and never echo a
  key or the URL.
- The Anthropic wiring is removed (`AnthropicModel`, `AnthropicProvider`, `anthropic_effort`,
  `anthropic_api_key`). Claude stays available through the router id `anthropic/claude-…`.

### 2. Settings

New optional fields: `openai_compatible_api_key` (`SecretStr | None = None`) and
`openai_compatible_base_url: str | None = None` (validated as an `http(s)://` URL when set, trailing
slash kept as given, blank becomes `None`). Removed: `anthropic_api_key`. The code default of
`agent_model` changes from the Anthropic id to `openai-compatible:openai/gpt-4o-mini`, so an
unconfigured install fails with a clear `agent_not_configured` (missing base URL) instead of a missing
Anthropic key; `.env.example` shows the OrcaRouter values as placeholders.
`eval_judge_model` (used later by evaluations) gets the same `openai-compatible:` form as default.
`.env.example` gains the variables in the "Agent / model provider" block in the same commit (the
env-example test enforces it). `agent_effort` keeps its `Literal`, its comment no longer says
"Anthropic".

### 3. Model settings (effort)

`ModelSettings(thinking=AGENT_EFFORT)` — Pydantic AI's unified thinking setting, translated for the
OpenAI chat API (`reasoning_effort`) and ignored by models that have no thinking parameter. No
provider-specific tuning.

- Known risk: some routes may reject a level such as `xhigh`/`max`, or the parameter itself; the
  provider error maps to `agent_provider_error` (refunded). The README says to lower `AGENT_EFFORT` in
  that case. No automatic retry or downgrade.

### 4. Structured output per model

Both agents have output validators, so Pydantic AI does not allow a per-run `output_type` override,
and `NativeOutput` on a model whose profile lacks `supports_json_schema_output` raises
`ModelFeatureUnsupportedError` before the request. The `auto`/default mode is not used: its default is
tool output, which ADR 0002 avoids on newer models.

- `build_model` returns a small frozen dataclass `BuiltModel(model, settings, output_mode)` with
  `output_mode: Literal["native", "prompted"]`: `"native"` when
  `model.profile.get("supports_json_schema_output", False)` (and for `test`), else `"prompted"`.
  The decision lives only in the factory; it reads Pydantic AI's profile, no new setting.
- `screening/agent.py` and `tailoring/agent.py` build their agent with a private
  `_build(output_type)` that registers the same validator, and expose
  `screening_agent_for(mode)` / `tailor_agent_for(mode)` returning one of two module-level agents
  (`NativeOutput(T)` or `PromptedOutput(T)`). The existing names `screening_agent` and `tailor_agent`
  remain the native ones so current tests keep working. Runners take the `BuiltModel` and pick the
  agent by `output_mode`. Instructions, prompts, validators and retry counts are identical in both
  modes; `agents/` still imports no provider module outside the factory.
- `run_errors.py` maps `pydantic_ai.exceptions.UserError` (which `ModelFeatureUnsupportedError`
  subclasses) to `agent_not_configured` before the generic `AgentRunError` branch, so a model that
  turns out to be unusable fails with a stable code and a refund.

### 5. Dependencies

`pydantic-ai-slim[openai,logfire]` in `backend/pyproject.toml` (the `anthropic` extra is removed),
`uv lock`. Tests or code importing `pydantic_ai.models.anthropic` (e.g.
`tests/agents/test_pydantic_ai_api.py`) are rewritten to the OpenAI classes or dropped if they only
checked Anthropic. The Docker image must still build.

### 6. Model name recorded on runs

`AgentResult.model_name` stays `settings.agent_model` (e.g. `openai-compatible:openai/gpt-4o-mini`).
It never contains a key or the base URL. Logs follow the existing rule: no keys, no URLs with
credentials, no prompts or outputs.

## Risks

- Prompted output on weak models fails more often; the grounding retries (2) and refunds cover it,
  quality is measured later in `evaluations-and-observability`.
- A router may serve a different model than requested or change it silently: recorded in ADR 0008 as a
  reproducibility limit; evaluations must record the exact `AGENT_MODEL` and endpoint host.
- OrcaRouter's handling of `reasoning_effort` is undocumented; see the effort fallback in decision 3.
