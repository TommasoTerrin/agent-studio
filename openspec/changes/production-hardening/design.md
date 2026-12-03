# Design: production-hardening

## Context

Full critical journey implemented. Single backend instance (ADR 0005), so in-process limits are coherent.

## Goals / Non-Goals

**Goals:** abuse protection, headers, verified security posture, E2E confidence in CI.
**Non-Goals:** distributed limits, cloud deployment, penetration testing.

## Decisions

- **Rate limiter**: a ~50-line sliding-window limiter (`collections.deque` per key, `asyncio.Lock`,
  periodic pruning) exposed as FastAPI dependencies `limit_auth` and `limit_runs`. No `slowapi`/Redis.
  Documented as per-process.
- **Client IP**: the Next proxy sets `X-Forwarded-For` from the incoming connection; the backend trusts it
  only when the peer address is in `TRUSTED_PROXY_IPS` (Docker network CIDR by default; new setting added to
  `.env.example`), otherwise uses the socket peer.
- **Body limit**: ASGI middleware checking `Content-Length` and counting streamed bytes (64 KiB).
- **Headers**: backend middleware adds API headers; `next.config.ts` `headers()` sets page headers. CSP uses
  nonces only if Next requires inline scripts; otherwise `script-src 'self'` plus the minimal hashes Next
  needs — verify in the browser console that no violations occur.
- **Security review**: checklist in `docs/security.md` (each endpoint: auth, ownership, CSRF, rate limit,
  error leakage, logging); every finding fixed or recorded as a known limitation.
- **E2E**: `@playwright/test` in `frontend/e2e/`, Chromium only, `baseURL` `http://localhost:3000`. CI job
  `e2e` runs `docker compose -f docker-compose.yml -f docker-compose.ci.yml up -d --wait` with
  `AGENT_MODEL=test`, a generated `.env` from `.env.example` plus CI secrets-free values, then
  `npx playwright test`; uploads the HTML report and traces on failure. Stable selectors via
  `data-testid` on key elements; users created via the UI with unique emails per test. The insufficient-credit
  test creates a user and spends credits through the UI (or sets `CREDITS_INITIAL_GRANT=1` in the CI override).

## Risks / Trade-offs

- [E2E flakiness from streaming timing] → assertions wait on visible state (`expect(...).toBeVisible()`),
  no fixed sleeps; test model is deterministic and fast.
- [Strict CSP breaking Next.js runtime] → verify in production build before enabling; fallback documented.
