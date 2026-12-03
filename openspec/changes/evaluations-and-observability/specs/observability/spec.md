# Spec Delta

## Purpose

Makes every request and agent run diagnosable through traces and logs while guaranteeing that secrets
and sensitive personal content are not captured by default.

## ADDED Requirements

### Requirement: Telemetry is optional
When `LOGFIRE_TOKEN` is not set, the application SHALL run normally and emit logs to the console only;
when it is set, traces and logs SHALL be exported to Logfire under `LOGFIRE_SERVICE_NAME` and `ENVIRONMENT`.

#### Scenario: No token
- **WHEN** the backend runs without `LOGFIRE_TOKEN`
- **THEN** all features work and nothing is sent to an external telemetry service

### Requirement: Run-level tracing
Each agent run SHALL produce one trace span named after the agent, with attributes run id, agent id,
conversation id, user id, model, outcome (`succeeded`/`failed`), error code, duration, input tokens and
output tokens, and SHALL contain the model request spans and validation retries of that run.

#### Scenario: Successful run trace
- **WHEN** a run succeeds with Logfire configured
- **THEN** a span with the run id contains child model-request spans and records token usage and outcome `succeeded`

#### Scenario: Retry visible
- **WHEN** the grounding validator forces a retry
- **THEN** the run's trace shows two model requests and an attribute or event recording the retry reason (unknown ids only, no content)

### Requirement: Request tracing
HTTP requests SHALL be traced with method, route template, status and duration, excluding health checks,
and the run span SHALL be linked to the request that started it.

#### Scenario: Correlation
- **WHEN** a user starts a run
- **THEN** the run span and the HTTP request span share a trace or are linked so that one can be found from the other

### Requirement: Sensitive data exclusion
Passwords, password hashes, session tokens, cookies, `Authorization` headers and API keys SHALL never be
recorded in logs or traces. Prompt content, brief text, candidate profile content and model outputs SHALL
NOT be recorded unless `LOGFIRE_INCLUDE_CONTENT=true`, which SHALL be refused in production.

#### Scenario: Default content policy
- **WHEN** a run executes with default settings
- **THEN** its spans contain no job description, profile text or report text

#### Scenario: Login attempt logged safely
- **WHEN** a login fails
- **THEN** the log entry records the event and outcome without the password or the full email address
