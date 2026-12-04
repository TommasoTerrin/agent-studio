# Tasks

## 1. Candidate profile

- [x] 1.1 Create branch `feat/prospect-agent`; add deps (`pydantic-ai-slim[anthropic,logfire]`, `pyyaml`) and confirm the installed Pydantic AI APIs named in design.md (`NativeOutput`, `output_validator`, `run_stream`, `usage` property, `FunctionModel`); verify with a short import smoke test
- [x] 1.2 Implement `CandidateProfile` models, loader and cross-reference validation (TDD: dangling evidence, duplicate id, missing file, invalid YAML); verify tests pass
- [x] 1.3 Write `profiles/example.synthetic.yaml` (synthetic, with deliberate gaps) and a profile template `profiles/TEMPLATE.yaml` with comments; verify it loads and the `EvidenceIndex` resolves every id
- [x] 1.4 Load the profile at startup (fail fast) and add `GET /api/v1/profile/public` with tests asserting no experience data is exposed

## 2. Agent platform pieces

- [x] 2.1 Implement `registry.py` (contract, registry, `AgentNotFound`) and `GET /api/v1/agents` with tests including a test-only extra agent; verify tests pass
- [ ] 2.2 Implement `model_factory.py` (anthropic with effort settings, `test` deterministic FunctionModel, passthrough) with unit tests that never touch the network (`ALLOW_MODEL_REQUESTS=False`); verify tests pass

## 3. Prospect Generator

- [x] 3.1 Implement `ProspectBrief`/`ProspectReport` schemas with validation tests (limits, enums, no score fields); verify tests pass
- [ ] 3.2 Write `instructions.md` and the agent with the grounding output validator; test with FunctionModel: valid output passes, unknown id triggers retry then success, persistent invalid output → `agent_output_invalid`; verify tests pass
- [ ] 3.3 Implement error mapping (timeout, provider error, refusal) with FunctionModel/fault-injection tests; verify each code is produced
- [ ] 3.4 Implement streaming progress via `run_stream`/`stream_output` and `ctx.emit`; test with a streaming FunctionModel that progress events arrive before completion; verify tests pass
- [ ] 3.5 Implement `prospect/definition.py` and register it with `credit_cost` from settings; verify `GET /api/v1/agents` lists it

## 4. Document rendering

- [ ] 4.1 Build the Jinja2 template and CSS with the frontend-design skill (screen + print styles); unit tests for escaping, determinism, evidence labels and synthetic label; verify tests pass
- [ ] 4.2 Visually verify a rendered sample in the browser and its print preview (A4, no awkward splits); save a screenshot under `docs/images/` for the README

## 5. Real-model verification

- [ ] 5.1 Implement the developer CLI; ask the user to fill `ANTHROPIC_API_KEY` in `.env` if missing (never read `.env`), then run one real generation with an example brief from `backend/evals/` or `docs/examples/`; verify the report is grounded (validator passed) and record model, tokens and latency in the PR description

## 6. Delivery

- [ ] 6.1 Document "Use your own profile" in README (copy template → `profiles/<name>.private.yaml` → set `CANDIDATE_PROFILE_PATH`); verify the steps with a copy of the synthetic profile
- [ ] 6.2 Run the full local verification (ruff, format check, pyright, unit + integration tests, frontend lint/typecheck/build, `docker compose up` smoke check) and record the outputs for the PR body; then run the final review (`/code-review` with Sonnet or Opus) on the branch diff and fix its findings; verify all checks are green locally after the fixes

## Workflow follow-up

Single CI run per change (see docs/development-workflow.md):

- Archive locally: `/openspec-archive-change prospect-agent`, then commit `docs(openspec): archive prospect-agent`.
- Push once, open the PR with `gh pr create`, wait with `gh pr checks --watch`; if red, fix locally, re-run the failing check, push and wait again.
- Squash-merge with `gh pr merge --squash --delete-branch`, then `git switch main && git pull`.
