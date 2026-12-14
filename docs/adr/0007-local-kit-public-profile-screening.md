# ADR 0007 — Local-only kit, public profile by default, self-service credits, job screening

- Status: Accepted (amends 0006)
- Date: 2026-12-14

## Context

ADR 0006 made Agent Studio a personal job-application kit whose only user is the candidate. Since
then the owner decided how it is actually used: it is a portfolio project that must be
production-ready "in theory", but it is run locally with Docker by the owner, and anyone who clones
or forks it runs it with their own model (`AGENT_MODEL`), their own API key and their own profile.
The Prospect Generator writes one qualitative report per opportunity, while job hunting needs several
postings compared at once with traceable, comparable numbers.

## Decision

1. **No real deployment.** The app is not hosted for others. Everything stays deployable (compose,
   migrations, security rules), but no operator-only gates are added for a hosted audience.
2. **Public profile as the default.** The owner's full profile and photo stay in
   `backend/profiles/private/` (gitignored, never in images). A committed public twin
   (`backend/profiles/tommaso-terrin.public.yaml` + photo) is identical except that phone, email and
   home location are removed (LinkedIn and GitHub stay) and client names and internal numbers are
   removed from hidden details. It is the `.env.example` default and is marked `metadata.public`,
   which the schema validates (no phone, email or location). Convention: every private context
   document has a committed `*.public.*` twin with personal contact data redacted. The synthetic
   profile remains the test profile. The CV of a synthetic or public profile is visible to every
   signed-in user; a private profile's CV stays admin-only.
3. **Credits are a self-service toy.** Each user pays their own provider bill, so credits only count
   spend. Any signed-in user may run agents (no owner-only gate) and may top up their own balance from
   the account page (bounded per click, idempotent, through the ledger). No payments (Stripe stays
   excluded).
4. **Job Screening replaces the Prospect Generator.** The model judges requirements and cites
   evidence; code validates the evidence, computes scores, keyword coverage and ranking. The Prospect
   Generator code and specs are removed; stored prospect conversations and documents are kept and
   shown read-only.

## Alternatives considered

- **Keep the Prospect Generator next to screening**: two agents to maintain and evaluate for one
  user's need; the report format did not compare postings.
- **Owner-only agent runs**: only meaningful for a hosted instance, which will not exist.
- **Synthetic profile as default**: hides the real portfolio content that the project exists to show.
- **Admin-granted credits only**: forces an operator step on every fork for a counter that protects
  nothing when users bring their own keys.

## Consequences

- Accepted risk: with no gate on runs, any account on an instance can see the hidden `details` texts
  of the configured profile through the evidence shown in its reports. The public twin's details are
  redacted; a fork that configures a private profile accepts this on its own instance.
- The public profile contains real (non-contact) personal data in git and in the backend image, by
  the owner's choice; private files remain excluded by `.gitignore`, `.dockerignore` and tests.
- The credit ledger gains a `self_topup` entry type; credits no longer act as a real spend cap.
- ADR 0006 still holds for "one structured profile is the source of truth"; its statement that the
  Prospect Generator keeps working until `job-screening` is fulfilled by this change.
