# Design: evaluations-and-observability

## Context

Logfire baseline (FastAPI + SQLAlchemy, `if-token-present`) exists from `foundation`. Pydantic Evals and
Pydantic AI are v2.78.x. `LLMJudge` defaults to an OpenAI model, so the judge model must always be passed.

## Goals / Non-Goals

**Goals:** useful traces with a deliberate privacy policy; a small, honest eval suite runnable on demand.
**Non-Goals:** CI-gated real-model evals, alerting, cost dashboards.

## Decisions

- **Instrumentation** in `core/telemetry.py`: `logfire.instrument_pydantic_ai(include_content=settings.logfire_include_content,
  include_binary_content=False)`, `logfire.instrument_httpx(capture_all=False)` (provider calls; check
  compatibility with the `httpx2` client used by the Anthropic provider — if not instrumented, rely on Pydantic
  AI model-request spans), FastAPI with `capture_headers=False`. `LOGFIRE_INCLUDE_CONTENT=true` rejected when
  `ENVIRONMENT=production` (settings validator).
- **Scrubbing**: Logfire default scrubbing kept; extra patterns for `cookie`, `set-cookie`, `jwt`, `session`,
  `api_key`. Emails logged only as a hash prefix (`user_id` preferred everywhere).
- **Run span**: `RunExecutor._run` wraps execution in `logfire.span("agent run {agent_id}", run_id=..., ...)`
  and sets usage/outcome attributes at the end; the span is started with the request's context captured when
  the task is launched (`opentelemetry.context` copied into the task) so it nests under the request trace.
- **Eval layout** (to be revised for the Job Screening agent, see the pointer in proposal.md)
  `backend/evals/prospect/`: `dataset.yaml` (Pydantic Evals format; inputs = `ProspectBrief`,
  metadata = `expected_supported`, `expected_gaps`, `category`), `evaluators.py` (`ValidSchema`, `Grounded`,
  `GapsDetected` — keyword/phrase matching against normalised requirement text, `NoForbiddenClaims`,
  `Complete`), `judge.py` (`LLMJudge(rubric=..., model=settings.eval_judge_model, include_input=True)`),
  `run.py` (CLI: `uv run python -m evals.prospect.run [--model anthropic:...] [--cases name,...]
  [--max-concurrency 2]`) which builds the task calling the agent definition directly (no HTTP, no credits),
  prints `report.print(include_input=False, include_output=False)` plus averages, and writes
  `evals/results/<timestamp>-<model>.json`.
- **Offline test**: `tests/evals/test_harness.py` runs the dataset with `AGENT_MODEL=test`, judge disabled, and
  asserts the deterministic evaluators execute (not that the stub scores well).
- **Docs**: `docs/evaluation.md` (methodology, evaluators, rubric, how to run, results table filled only from a
  real run), `docs/observability.md` (what is traced, privacy policy, how to configure, screenshot of a trace,
  placeholder for the public trace link the user will provide).

## Risks / Trade-offs

- [Keyword-based gap detection is brittle] → requirement phrases in the dataset are chosen to be distinctive;
  the evaluator reports matched/unmatched phrases for transparency; the judge covers nuance.
- [Real-model eval cost] → 8 cases × 1 run, concurrency 2; cost printed from Pydantic AI usage.
- [Judge bias toward verbose outputs] → rubric penalises unsupported claims and rewards concision.
