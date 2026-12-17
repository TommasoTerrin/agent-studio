# Design: model-providers

Context: ADR 0002 (Pydantic AI, one factory knows providers), ADR 0007 (local kit, each fork brings
its own model and key). ADR 0008, written in this change, supersedes 0002. Pydantic AI APIs below
were checked in the installed package (`pydantic-ai-slim` ≥ 2.78) and must be re-checked with the
`building-pydantic-ai-agents` skill and the package source before coding.

## Decisions

### 1. Model strings and providers

`AGENT_MODEL` is split on the **first** `:` into provider and model id (ids may contain `/` or `:`,
e.g. `openai-compatible:deepseek/deepseek-v4.1-flash`, `openai-compatible:llama3.3:70b`).

| Prefix | Model object | Provider | Credentials (from `Settings`) |
|---|---|---|---|
| `test` | `FunctionModel` (unchanged) | — | — |
| `anthropic` | `AnthropicModel` | `AnthropicProvider(api_key=...)` | `ANTHROPIC_API_KEY` required |
| `openai` | `OpenAIResponsesModel` | `OpenAIProvider(api_key=...)` | `OPENAI_API_KEY` required |
| `google` | `GoogleModel` | `GoogleProvider(api_key=...)` (Gemini API, not Vertex) | `GOOGLE_API_KEY` required |
| `openai-compatible` | `OpenAIChatModel` | `OpenAICompatibleProvider("openai-compatible", base_url=..., api_key=...)` | `OPENAI_COMPATIBLE_BASE_URL` required, `OPENAI_COMPATIBLE_API_KEY` optional |

- Keys are always passed explicitly. `OpenAIProvider` and `GoogleProvider` fall back to
  `OPENAI_API_KEY`/`GOOGLE_API_KEY` in the process environment, and Compose injects the whole `.env`
  into the container; the factory checks the `Settings` value first so a missing key is
  `agent_not_configured` with a clear message, not a provider exception. `OpenAICompatibleProvider`
  never reads `OPENAI_API_KEY`, so the OpenAI key cannot leak to a third-party endpoint; with no
  compatible key it sends a placeholder (local Ollama/vLLM need none).
- Responses API for OpenAI itself (current API); Chat Completions for compatible endpoints, the API
  almost all of them implement. The compatible provider derives the model profile from the
  `vendor/model` prefix of the id (DeepSeek, Qwen, Llama, Mistral…), so features are not guessed.
- Unknown prefixes are refused (`agent_not_configured`, message lists the supported prefixes). The
  `infer_model` pass-through is removed: it read keys from the process environment, which ADR 0008
  forbids, and every supported provider is now explicit.
- Empty model id, blank key (`SecretStr("")`) and blank base URL count as missing. Messages name the
  variable (`OPENAI_COMPATIBLE_BASE_URL is not set for openai-compatible models.`) and never echo a
  key or the URL.

### 2. Settings

New optional fields: `openai_api_key`, `google_api_key`, `openai_compatible_api_key`
(`SecretStr | None = None`) and `openai_compatible_base_url: str | None = None` (validated as an
`http(s)://` URL when set, trailing slash kept as given). `.env.example` gains them in the
"Agent / model provider" block in the same commit (the env-example test enforces it). `agent_effort`
keeps its `Literal`, its comment no longer says "Anthropic".

### 3. Model settings (effort)

- Anthropic: `AnthropicModelSettings(anthropic_effort=AGENT_EFFORT)` as today.
- OpenAI, Google, compatible: `ModelSettings(thinking=AGENT_EFFORT)` — Pydantic AI's unified thinking
  setting, translated per provider (`reasoning.effort`, `thinking_config`, `reasoning_effort`) and
  ignored by models that have no thinking parameter. No provider-specific tuning beyond this.
- Known risk: some compatible routes may reject a level such as `xhigh`/`max`, or the parameter
  itself; the provider error maps to `agent_provider_error` (refunded). The README says to lower
  `AGENT_EFFORT` in that case. No automatic retry or downgrade.

### 4. Structured output per model

Both agents have output validators, so Pydantic AI does not allow a per-run `output_type` override,
and `NativeOutput` on a model whose profile lacks `supports_json_schema_output` raises
`ModelFeatureUnsupportedError` before the request. The `auto`/default mode is not used: its default is
tool output, which ADR 0002 avoids on newer Claude models.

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

`pydantic-ai-slim[anthropic,openai,google,logfire]` in `backend/pyproject.toml`, `uv lock`. The
Docker image must still build; the size increase is accepted (no lazy install).

### 6. Model name recorded on runs

`AgentResult.model_name` stays `settings.agent_model` (e.g. `openai-compatible:deepseek/...`). It
never contains a key or the base URL. Logs follow the existing rule: no keys, no URLs with
credentials, no prompts or outputs.

## Risks

- Prompted output on weak models fails more often; the grounding retries (2) and refunds cover it,
  quality is measured later in `evaluations-and-observability`.
- A compatible router may serve a different model than requested or change it silently: recorded in
  ADR 0008 as a reproducibility limit; evaluations must record the exact `AGENT_MODEL` and endpoint
  host.
