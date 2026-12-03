# ADR 0003 — PostgreSQL as the only datastore; artifacts on a local volume

- Status: Accepted
- Date: 2026-12-03

## Context

The application stores users, credits, conversations, messages, runs, structured
agent results and generated HTML documents. It must survive restarts, run with
`docker compose up`, and avoid infrastructure without a concrete requirement.

## Decision

- **PostgreSQL 17** is the only database. SQLAlchemy 2.x (async, `asyncpg`) and
  Alembic migrations. JSONB for message parts, structured agent output and run metadata.
- No Redis, queues, vector databases or caches. The single active candidate profile is a
  validated YAML file loaded deterministically (no RAG/embeddings).
- Generated HTML artifacts are files on a **persistent Docker volume**, written through a
  small `ArtifactStorage` protocol (`put`, `open`, `delete`) with one implementation,
  `LocalArtifactStorage`. PostgreSQL stores only artifact metadata (key, MIME type,
  size, SHA-256, owner, run).
- Storage keys are server-generated (`<user_id>/<artifact_id>.html`), never derived from
  user input, and resolved under the storage root to prevent path traversal.

## Alternatives considered

- **Blobs in PostgreSQL (bytea)**: simple, but bloats the database and backups; rejected
  by the brief and unnecessary.
- **MinIO / S3 / R2**: an extra service with no multi-node need. The storage protocol keeps
  an S3 implementation a drop-in addition.
- **SQLite for tests**: would not exercise row locking, partial unique indexes or JSONB.
  Integration tests use real PostgreSQL.

## Consequences

- Backend instances must share the artifact volume; horizontal scaling would require the
  S3 implementation first (documented limitation).
- Database and artifact volume must be backed up together for consistency.
