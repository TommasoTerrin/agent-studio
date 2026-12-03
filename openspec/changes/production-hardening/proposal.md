# Proposal: production-hardening

## Why

The critical journey works after `chat-and-artifacts`; this slice makes it safe to expose publicly and
proves it with browser-level tests: abuse limits, security headers, a security review of every endpoint,
and E2E coverage of the flows a visitor actually uses.

## What Changes

- In-process rate limiting for authentication attempts (per client IP) and run submissions (per user),
  returning 429 with `Retry-After`.
- Security headers on all web pages and API responses (CSP for the app, HSTS when secure cookies are on,
  frame, referrer and content-type protections).
- Request body size limits.
- A documented security review of all endpoints (ownership, CSRF, error leakage, logging) with fixes.
- Playwright E2E suite (TypeScript) against the full Docker stack with `AGENT_MODEL=test`, added to CI:
  sign-up and credit visibility; brief submission with streaming and artifact preview; insufficient credits.
- Final documentation pass: README complete (screenshots/GIF, architecture, limitations), CLAUDE.md
  accuracy, release tag `v0.1.0`.

Out of scope: distributed rate limiting (single instance), WAF/CDN configuration, deployment to a cloud host.

Depends on: `chat-and-artifacts`, `evaluations-and-observability`.

## Capabilities

### New Capabilities
- `request-protection`: rate limits, size limits and security headers applied to incoming requests and responses.

### Modified Capabilities
(none)

## Impact

Middleware in the backend, `headers()` in `next.config.ts`, a `frontend/e2e/` Playwright project, a new
`e2e` CI job using `docker compose`, README/docs updates.
