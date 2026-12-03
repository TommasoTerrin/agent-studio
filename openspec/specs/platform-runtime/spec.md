# platform-runtime Specification

## Purpose

Defines how the Agent Studio services start, report their health, validate configuration
and report errors, so that operators and the frontend can rely on consistent behavior.

## Requirements

### Requirement: Liveness and readiness endpoints
The backend SHALL expose `GET /api/v1/health/live`, which returns 200 whenever the process
serves requests, and `GET /api/v1/health/ready`, which returns 200 only when the database
answers a query and 503 otherwise. Neither endpoint requires authentication.

#### Scenario: Database reachable
- **WHEN** a client calls `GET /api/v1/health/ready` while PostgreSQL is available
- **THEN** the response status is 200 with body `{"status": "ok"}`

#### Scenario: Database unreachable
- **WHEN** a client calls `GET /api/v1/health/ready` while PostgreSQL is unavailable
- **THEN** the response status is 503 and the body identifies the database check as failing

### Requirement: Configuration validated at startup
The backend SHALL load configuration from environment variables and the `.env` file and
SHALL refuse to start, with an error naming the missing or invalid variables, when a required
setting is absent or invalid. Secret values SHALL NOT appear in that error or in logs.

#### Scenario: Missing JWT secret
- **WHEN** the backend starts with `JWT_SECRET_KEY` empty
- **THEN** startup fails with a message naming `JWT_SECRET_KEY` and no secret value is printed

#### Scenario: Test model refused in production
- **WHEN** the backend starts with `ENVIRONMENT=production` and `AGENT_MODEL=test`
- **THEN** startup fails with a configuration error

### Requirement: Documented environment variables stay in sync
Every setting read by the backend and every variable used by Compose or the frontend SHALL be
listed in `.env.example`, and `.env.example` SHALL NOT list unused variables.

#### Scenario: Undocumented setting added
- **WHEN** a developer adds a backend setting without adding it to `.env.example`
- **THEN** the automated test suite fails and names the missing variable

### Requirement: Uniform error responses
API errors SHALL be returned as `application/problem+json` bodies containing at least
`type`, `title`, `status` and a stable machine-readable `code`. Unhandled exceptions SHALL
produce a 500 problem response without stack traces or internal details.

#### Scenario: Unknown route
- **WHEN** a client requests a non-existent `/api/v1/` path
- **THEN** the response is 404 with content type `application/problem+json` and a `code`

#### Scenario: Unhandled server error
- **WHEN** an endpoint raises an unexpected exception
- **THEN** the response is 500 with a generic problem body and the exception is logged server-side

### Requirement: Streaming check for non-production environments
When `ENVIRONMENT` is not `production`, the backend SHALL expose `GET /api/v1/system/stream-check`,
an SSE stream that emits a numbered event at least every second for five seconds, then ends.
In production the endpoint SHALL return 404.

#### Scenario: Streaming through the web proxy
- **WHEN** a client requests `/api/v1/system/stream-check` through the frontend origin
- **THEN** events arrive incrementally (the first event well before the stream ends) rather than all at once

### Requirement: Single command local startup
The full stack SHALL start with `docker compose up` from a configured `.env`, applying
database migrations automatically before the backend reports ready, and data in PostgreSQL
and the artifact volume SHALL persist across container restarts.

#### Scenario: Fresh start
- **WHEN** a developer runs `docker compose up` on a clean machine with a filled `.env`
- **THEN** postgres, backend and frontend become healthy and the web app is reachable on port 3000
