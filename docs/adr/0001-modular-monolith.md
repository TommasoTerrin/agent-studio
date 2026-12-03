# ADR 0001 — Modular monolith with layered modules

- Status: Accepted
- Date: 2026-12-03

## Context

Agent Studio has a handful of tightly related responsibilities (identity, credits,
conversations, agent runs, artifacts) and a single team/developer. Credit debits,
run creation and refunds must be transactionally consistent with each other.
The project must ship a working first release in one day and remain easy to
extend with new agents.

## Decision

Build **one FastAPI application** organised as a modular monolith:

- `core/` — settings, security primitives, errors, logging/telemetry setup.
- `db/` + `models/` — SQLAlchemy engine/session and persistence models.
- `api/` — thin routers and shared dependencies (auth, pagination). No business logic.
- `modules/<name>/` — business services per responsibility: `auth`, `credits`,
  `conversations`, `runs`, `artifacts`. Services own transactions and invariants.
- `agents/` — AI-specific code only: a registry, a model factory, and one package per
  agent (`agents/prospect/`) with its instructions, deps, I/O schemas and rendering.

Dependency direction: `api → modules → (models, agents)`. Agents never import
modules; the `runs` module invokes agents through a small `AgentDefinition`
contract from the registry. A new agent is a new package plus a registry entry.

The frontend is a separate Next.js app that only renders UI and proxies `/api/*`
to FastAPI (see ADR 0005).

## Alternatives considered

- **Microservices** (auth, credits, agent workers): distributed transactions for
  debit/refund, more containers and failure modes, no scaling need. Rejected.
- **Full DDD / hexagonal with repositories and ports everywhere**: abstraction
  without payoff at this size; SQLAlchemy sessions are used directly in services.
- **Next.js full-stack (vercel/chatbot as is)**: would split business logic between
  two runtimes and add Auth.js/Drizzle/Neon. Rejected (ADR 0005).

## Consequences

- One deployable backend, one database transaction scope for credit-sensitive flows.
- Module boundaries are enforced by convention and review, not by process isolation.
- Agent execution runs in-process (asyncio). The `runs` module exposes an execution
  boundary that could later dispatch to a durable queue if load requires it.
