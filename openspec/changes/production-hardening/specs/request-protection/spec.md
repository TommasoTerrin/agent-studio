# Spec Delta

## Purpose

Protects the service and its users from brute force, abuse and common web attacks through rate limits,
request size limits and security headers.

## ADDED Requirements

### Requirement: Authentication rate limit
Login and registration attempts SHALL be limited per client IP to `RATE_LIMIT_AUTH_PER_MINUTE` per rolling
minute. Excess attempts SHALL receive 429 with code `rate_limited` and a `Retry-After` header, without
evaluating credentials.

#### Scenario: Brute force
- **WHEN** a client sends 11 login attempts within a minute with the default limit of 10
- **THEN** the 11th receives 429 with `Retry-After` and the password is not checked

### Requirement: Run submission rate limit
Run submissions SHALL be limited per user to `RATE_LIMIT_RUNS_PER_MINUTE` per rolling minute, checked before
any credit is debited.

#### Scenario: Rapid submissions
- **WHEN** a user exceeds the run submission limit
- **THEN** the excess request receives 429 and no credit is debited

### Requirement: Client identity behind the proxy
The client IP used for rate limiting SHALL come from the forwarding header set by the trusted frontend proxy
only; forwarding headers from untrusted sources SHALL be ignored.

#### Scenario: Spoofed header
- **WHEN** a request reaching the backend directly sets a forged `X-Forwarded-For`
- **THEN** the limiter keys on the connection address, not the forged value

### Requirement: Request size limits
Requests with bodies larger than 64 KiB SHALL be rejected with 413 before parsing.

#### Scenario: Oversized brief
- **WHEN** a client posts a 1 MiB body to the run endpoint
- **THEN** the response is 413 and nothing is persisted or debited

### Requirement: Security headers
Web pages SHALL be served with a Content Security Policy restricting scripts to the app's own origin,
`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options:
DENY` (except artifact content, which allows same-origin framing), a restrictive `Permissions-Policy`, and
`Strict-Transport-Security` when served over HTTPS.

#### Scenario: Workspace headers
- **WHEN** a browser loads the workspace page
- **THEN** the response includes CSP, nosniff, referrer policy and frame protection headers
