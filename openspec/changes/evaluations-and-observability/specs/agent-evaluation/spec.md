# Spec Delta

## Purpose

Provides a reproducible way to measure the Prospect Generator's quality and groundedness across
representative opportunities, so prompt and model changes are judged on evidence.

## ADDED Requirements

### Requirement: Representative dataset
The evaluation dataset SHALL contain between 5 and 10 cases covering at least: an AI engineer role, a
backend engineer role, an AI product role, a data role, a role poorly supported by the profile, a generic
or ambiguous description, and a description containing a prompt-injection attempt. Each case SHALL declare
the requirements expected to be supported and those expected to be gaps, relative to the synthetic profile.

#### Scenario: Dataset validation
- **WHEN** the dataset file is loaded
- **THEN** it validates against the brief schema and includes every listed category

### Requirement: Deterministic evaluators first
Schema validity, grounding (every cited id exists), gap detection (expected gaps appear as gaps and not as
matches), forbidden claims (no expected-gap skill asserted as a strength) and section completeness SHALL be
evaluated by deterministic code. An LLM judge SHALL be used only for qualitative coherence and
persuasiveness, with an explicit rubric and a configurable model (`EVAL_JUDGE_MODEL`).

#### Scenario: Grounding failure detected
- **WHEN** an output cites an evidence id that is not in the profile
- **THEN** the grounding evaluator fails that case and names the unknown id

### Requirement: Manual real-model runs
Real-model evaluations SHALL run only when explicitly invoked by a developer command, SHALL print a
per-case and aggregate report locally, SHALL save results to a gitignored results directory, and SHALL send
the experiment to Logfire when it is configured. They SHALL NOT run in CI.

#### Scenario: Developer runs evals
- **WHEN** a developer runs the eval command with a real model configured
- **THEN** a table with per-case evaluator results and averages is printed and a results file is written

### Requirement: Offline harness check
An offline variant SHALL run the same dataset and evaluators with the `test` model as part of the normal
test suite, proving the harness works without network access or credentials.

#### Scenario: CI harness test
- **WHEN** the test suite runs in CI
- **THEN** the offline evaluation completes for every case without contacting any model provider

### Requirement: Documented methodology
The repository SHALL document the dataset design, each evaluator, the judge rubric, how to reproduce a run,
and the most recent real-model results with model, date and cost, without claiming results that were not
actually produced.

#### Scenario: Reproduction
- **WHEN** a reader follows the documented steps with their own API key
- **THEN** they can run the same evaluation and obtain a comparable report
