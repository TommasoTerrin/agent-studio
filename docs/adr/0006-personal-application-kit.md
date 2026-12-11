# ADR 0006 — Personal job-application kit: the candidate is the only user

- Status: Accepted
- Date: 2026-12-11

## Context

Agent Studio started as an HR-facing "prospect report" generator with open registration. There is no
realistic HR user, and the only real usage data available comes from the owner, who is the candidate.
Screening or ranking candidates on the employer side is classed as high-risk by the EU AI Act; a
candidate-side tool that helps one person apply to jobs stays clear of that.

## Decision

The product becomes a personal job-application kit whose only user is the candidate (the deployment
owner). One structured, validated candidate profile is the source of truth for the CV, for evidence
used by the model and for later tailoring.

Planned change order: `cv-profile-and-template`, `job-screening`, `tailored-summary`,
`company-context`, `evaluations-and-observability`, `production-hardening`.

## Alternatives considered

- **Keep the HR-facing product**: no real users, regulatory exposure, no real data to learn from.
- **Multi-candidate SaaS**: per-user profiles and consent handling are out of proportion for a
  personal tool.

## Consequences

- Authentication and the credit ledger stay; credits act as a spend cap on model calls.
- Profile data is sent to the model provider on each run. This is acceptable for personal use; phone,
  email and image paths are excluded from the prompt.
- The Prospect Generator keeps working until `job-screening` replaces it.
- Private profile files and images live under `backend/profiles/private/` or `*.private.*` and are
  never committed or baked into images.
