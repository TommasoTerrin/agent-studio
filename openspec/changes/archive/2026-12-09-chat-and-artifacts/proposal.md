# Proposal: chat-and-artifacts

## Why

This slice turns the pieces into the product: a signed-in user opens a Prospect Generator
conversation, submits an opportunity brief, watches the agent work in real time, and gets a
document they can preview, download and print — with credits charged once and refunded on failure.

## What Changes

- Conversations and messages (owner-scoped, persisted UI message parts).
- Agent runs: creation with atomic credit debit, background execution decoupled from the HTTP
  request, success persistence, failure handling with idempotent refund, one active run per user,
  recovery of runs interrupted by a crash, run detail endpoint.
- SSE streaming of run progress in the AI SDK UI Message Stream v1 format.
- Artifacts: local volume storage behind a storage interface, metadata, inline preview with a
  restrictive CSP, download as attachment.
- Chat workspace UI: conversation history sidebar, brief composer, streaming assistant message
  with run status, artifact preview panel with download and print, error and insufficient-credit states.

Out of scope: editing/deleting conversations, resuming a live stream after reload (results are shown
from persistence), multiple agents in the UI (the catalog is used but only one agent exists).

Depends on: `identity-and-credits`, `prospect-agent`.

## Capabilities

### New Capabilities
- `conversations`: creating, listing and reading a user's conversations and their messages.
- `agent-runs`: the lifecycle, billing, failure and recovery rules of an agent execution.
- `run-streaming`: the live event stream a client receives while a run executes.
- `artifacts`: storing, previewing and downloading generated documents.
- `chat-workspace`: the browser experience of running the agent and using its documents.

### Modified Capabilities
- `prospect-document`: the document's root `lang` follows a new `language` field of the report.

## Impact

`ProspectReport` gains a `language` field (`backend/app/agents/prospect/schemas.py`) and the renderer
sets `<html lang>` from it. New tables `conversations`, `messages`, `agent_runs`, `artifacts` and FK
`credit_transactions.run_id → agent_runs.id`; new endpoints under `/api/v1/conversations`,
`/api/v1/runs`, `/api/v1/artifacts`; frontend deps `ai`, `@ai-sdk/react`; components adapted from
vercel/chatbot (Apache-2.0) and shadcn AI Elements patterns.
