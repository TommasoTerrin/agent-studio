# Proposal: evaluations-and-observability

## Why

An agent that "seems to work" is not enough for production: we need repeatable evidence of report
quality and groundedness when prompts or models change, and traces that explain what a run did, how
long it took and what it cost — without leaking personal data.

## What Changes

- Full Logfire instrumentation of agent runs: Pydantic AI spans (content excluded by default), a
  run-level span carrying run id, agent id, user id (opaque UUID), model, token usage and outcome,
  HTTP client spans for provider calls, and consistent correlation between request, run and model spans.
- A Pydantic Evals dataset of 8 representative opportunities (AI engineer, backend engineer, AI product,
  data, poorly supported role, ambiguous/generic description, prompt-injection attempt, non-English JD)
  with expected supported/unsupported requirements.
- Deterministic evaluators (schema validity, grounding, gap detection, forbidden-claim checks,
  completeness) and one LLM judge for qualitative coherence/persuasiveness.
- A manual evaluation runner (real model, opt-in) writing a local report and, when configured, sending
  results to Logfire; a CI-safe offline variant using the `test` model that exercises the eval harness.
- Documentation of methodology, how to reproduce, and a placeholder for a public example trace.

Out of scope: automatic real-model evals in CI, dashboards/alerts, prompt optimisation loops.

Depends on: `chat-and-artifacts` (run-level spans), `prospect-agent` (agent under test).

## Capabilities

### New Capabilities
- `observability`: what is traced and logged for requests and agent runs, and what must never be captured.
- `agent-evaluation`: how agent quality is measured, reproduced and reported.

### Modified Capabilities
(none)

## Impact

New `backend/evals/` package and dataset; `logfire` instrumentation wiring in `core/telemetry.py` and the
run executor; deps `pydantic-evals[logfire]`; README/docs sections.
