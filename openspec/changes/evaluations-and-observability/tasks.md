# Tasks

## 1. Observability

- [ ] 1.1 Create branch `feat/evals-observability`; extend `core/telemetry.py` (Pydantic AI instrumentation with content flag, httpx, scrubbing patterns, production guard for content flag) with settings tests; verify the app starts with and without `LOGFIRE_TOKEN`
- [ ] 1.2 Add the run-level span with attributes and request-context propagation into the executor task; verify with an in-memory span exporter test (`logfire.testing` / capfire) that a run span contains model spans, usage and outcome and no brief/profile text
- [ ] 1.3 Audit logging for sensitive data (auth, runs, errors) with a test asserting passwords, tokens and cookies never appear in captured logs; verify tests pass
- [ ] 1.4 Write `docs/observability.md` with the content policy, configuration steps and a clearly marked placeholder for the public example trace link; verify links and commands

## 2. Evaluations

- [ ] 2.1 Add `pydantic-evals[logfire]`; write `evals/prospect/dataset.yaml` with 8 cases covering every required category and expected supported/gap requirements; verify it loads and validates against `ProspectBrief`
- [ ] 2.2 Implement deterministic evaluators with unit tests on hand-made reports (pass and fail cases for each); verify tests pass
- [ ] 2.3 Implement the LLM judge with an explicit rubric and configurable model (never defaulting to a non-configured provider); verify construction without network in tests
- [ ] 2.4 Implement the eval runner CLI (model override, case filter, concurrency, local results file, Logfire experiment when configured) and the offline harness test with `AGENT_MODEL=test`; verify the offline test passes in the normal suite
- [ ] 2.5 With the user's API key configured, run the real-model evaluation once; verify the report and results file exist, and record actual scores, model, date and cost in `docs/evaluation.md` (no fabricated numbers)
- [ ] 2.6 Write `docs/evaluation.md` (methodology, evaluators, rubric, reproduction) and link it from README; verify the reproduction steps as written

## 3. Delivery

- [ ] 3.1 Run full verification; push, open PR, get CI green via `gh pr checks`, run `/openspec-archive-change` on the branch and push (CI green again), then squash-merge and sync `main`

## Workflow follow-up

- On the feature branch, after CI is green and before squash-merge: run `/openspec-archive-change evaluations-and-observability`, commit, push, wait for CI (see docs/development-workflow.md).
- The user generates a public Logfire trace link; replace the placeholder in README and `docs/observability.md`.
