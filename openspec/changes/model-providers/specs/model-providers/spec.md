## Purpose

Lets each local installation choose the model behind its agent from configuration alone, across
Anthropic, OpenAI, Google Gemini and any OpenAI-compatible endpoint, with credentials taken only from
the application settings and clear failures when the configuration is incomplete.

## ADDED Requirements

### Requirement: Model selection from configuration
The model used by every model-backed run SHALL be selected only by `AGENT_MODEL`, in the form
`<provider>:<model id>` split at the first colon, where provider is one of `anthropic`, `openai`,
`google` or `openai-compatible`, or the literal `test`. Changing provider SHALL need only configuration
changes, no code change. Each run SHALL use exactly that one model: no routing, fallback or per-agent
model.

#### Scenario: Model id with slashes and colons
- **WHEN** `AGENT_MODEL=openai-compatible:deepseek/deepseek-v4.1-flash` or
  `openai-compatible:llama3.3:70b` and the endpoint is configured
- **THEN** the run calls that endpoint with the model id `deepseek/deepseek-v4.1-flash` or
  `llama3.3:70b` respectively

#### Scenario: Unsupported provider
- **WHEN** a screening is started with `AGENT_MODEL=mistral:some-model` or `AGENT_MODEL=nonsense`
- **THEN** the run fails with code `agent_not_configured`, its credits are refunded, no model request
  is made, and the error text lists the supported providers

#### Scenario: Model name recorded
- **WHEN** a run succeeds with `AGENT_MODEL=google:gemini-3-flash-preview`
- **THEN** the stored run records `google:gemini-3-flash-preview` as its model name and no key or URL

### Requirement: Provider credentials
Each provider SHALL use only its own key from the application settings, never keys found elsewhere
in the process environment: `ANTHROPIC_API_KEY` for `anthropic`, `OPENAI_API_KEY` for `openai`
(Responses API), `GOOGLE_API_KEY` for `google` (Gemini API). Every variable SHALL be documented in
`.env.example`.

#### Scenario: Key only in the process environment
- **WHEN** `AGENT_MODEL=openai:<id>`, the setting `OPENAI_API_KEY` is empty and the process
  environment holds an `OPENAI_API_KEY`
- **THEN** the run fails with `agent_not_configured` and no request is made

### Requirement: OpenAI-compatible endpoint
The `openai-compatible` provider SHALL call the Chat Completions API at `OPENAI_COMPATIBLE_BASE_URL`
(required) with `OPENAI_COMPATIBLE_API_KEY` (optional). The OpenAI key SHALL never be sent to it.

#### Scenario: Compatible endpoint without key
- **WHEN** `AGENT_MODEL=openai-compatible:llama3.3` with `OPENAI_COMPATIBLE_BASE_URL` set and
  `OPENAI_COMPATIBLE_API_KEY` empty
- **THEN** the run is attempted against that base URL without an API key from any other variable

#### Scenario: OpenAI key stays with OpenAI
- **WHEN** both `OPENAI_API_KEY` and `OPENAI_COMPATIBLE_API_KEY` are set and the model is
  `openai-compatible:<id>`
- **THEN** requests to the compatible endpoint carry only the compatible key

#### Scenario: Invalid base URL rejected at startup
- **WHEN** `OPENAI_COMPATIBLE_BASE_URL` is set to a value that is not an `http` or `https` URL
- **THEN** the backend refuses to start with a settings validation error

### Requirement: Not-configured failures
A run whose model cannot be used SHALL fail before any model request with code
`agent_not_configured` and SHALL be refunded. The error text SHALL name the missing variable or the
problem and SHALL never contain a key or the base URL. Missing means unset, empty or blank.

#### Scenario: Missing key
- **WHEN** a screening is started with `AGENT_MODEL=openai:<id>` and `OPENAI_API_KEY` is empty
- **THEN** the run fails with `agent_not_configured`, the text names `OPENAI_API_KEY`, and the
  balance is unchanged after the refund

#### Scenario: Missing base URL
- **WHEN** a tailor run is started with `AGENT_MODEL=openai-compatible:<id>` and no
  `OPENAI_COMPATIBLE_BASE_URL`
- **THEN** the run fails with `agent_not_configured`, the text names `OPENAI_COMPATIBLE_BASE_URL`,
  and the credit is refunded

#### Scenario: Missing model id
- **WHEN** `AGENT_MODEL=google:`
- **THEN** the run fails with `agent_not_configured` and the text says no model id is given

#### Scenario: Model rejects a required feature
- **WHEN** the selected model refuses a feature the run needs before any request is sent
- **THEN** the run fails with `agent_not_configured` and is refunded, not with an unhandled error

### Requirement: Structured output adapts to the model
Screening and tailoring runs SHALL request JSON-schema (native) structured output when the selected
model supports it and prompted structured output otherwise, decided from the model's capabilities
known to the agent framework, without any setting. Instructions, grounding checks, retry limits and
the resulting documents SHALL be the same in both modes.

#### Scenario: Model without JSON-schema output
- **WHEN** a screening runs on an OpenAI-compatible model whose capabilities do not include
  JSON-schema output
- **THEN** the run uses prompted output, applies the same grounding checks and at most 2 output
  retries, and produces the same kind of report as with native output

#### Scenario: Model with JSON-schema output
- **WHEN** a screening runs on `anthropic:<id>`, `openai:<id>` or `google:<id>` models that support
  JSON-schema output
- **THEN** the run uses native structured output, as before this change

### Requirement: Reasoning effort per provider
`AGENT_EFFORT` (`low`, `medium`, `high`, `xhigh`, `max`) SHALL apply to every provider: as the
Anthropic effort for `anthropic`, and as the provider's reasoning or thinking level for the other
providers. Models without such a setting SHALL ignore it. A provider that rejects the value SHALL fail
the run with `agent_provider_error` and a refund, with no automatic change of level.

#### Scenario: Effort on a compatible endpoint
- **WHEN** `AGENT_MODEL=openai-compatible:<reasoning model>` and `AGENT_EFFORT=medium`
- **THEN** the request carries a medium reasoning level

#### Scenario: Effort rejected
- **WHEN** the endpoint rejects the configured effort level
- **THEN** the run fails with `agent_provider_error` and its credits are refunded

### Requirement: Offline model and tests
`AGENT_MODEL=test` SHALL keep the deterministic offline model, still refused when
`ENVIRONMENT=production`. Unit and integration tests and CI SHALL never send a request to any
provider, for every provider prefix, and SHALL not need any provider key.

#### Scenario: Provider objects built without network
- **WHEN** the tests build a model for each provider prefix with fake keys and model requests
  disabled
- **THEN** each build succeeds or fails with `agent_not_configured` as specified, and no network
  request is made
