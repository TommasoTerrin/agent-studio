# Architecture decision records

Agents read this index and open only the ADRs relevant to the task whose status is Accepted.

- [0001 — Modular monolith with layered modules](0001-modular-monolith.md) — Accepted
- [0002 — Pydantic AI with a pluggable model provider](0002-pydantic-ai-pluggable-provider.md) — Superseded by 0008
- [0003 — PostgreSQL as the only datastore; artifacts on a local volume](0003-postgres-and-local-artifact-storage.md) — Accepted
- [0004 — Transactional credit wallet with an immutable ledger](0004-transactional-credit-ledger.md) — Accepted
- [0005 — Same-origin web topology and decoupled run streaming](0005-same-origin-topology-and-run-streaming.md) — Accepted
- [0006 — Personal job-application kit](0006-personal-application-kit.md) — Accepted (amended by 0007)
- [0007 — Local-only kit, public profile by default, self-service credits, job screening](0007-local-kit-public-profile-screening.md) — Accepted
- [0008 — One OpenAI-compatible provider chosen from configuration](0008-model-providers.md) — Accepted (supersedes 0002)
- [0009 — Profile editing and versioning](0009-profile-editing-and-versioning.md) — Accepted (amends 0007 for the "profile is not editable" consequence)
