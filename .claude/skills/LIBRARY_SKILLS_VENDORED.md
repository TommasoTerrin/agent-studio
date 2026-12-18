# Vendored library skills

Official skills from the library maintainers, vendored **unmodified** so every session and agent gets
current, version-correct API guidance (models' training data predates Pydantic AI v2 and AI SDK 7).

| Skill | Upstream | Commit | License |
|---|---|---|---|
| `building-pydantic-ai-agents/` (v1.1.2) | [pydantic/skills](https://github.com/pydantic/skills) `skills/building-pydantic-ai-agents` | `06d0f39341721a983bd6ac931e3629d2006ed70d` (2026-11-24) | MIT — `licenses/pydantic-skills-MIT.txt` |
| `logfire-instrumentation/` | pydantic/skills `skills/logfire-instrumentation` | same | MIT |
| `logfire-evals/` (Pydantic Evals + Logfire) | pydantic/skills `skills/logfire-evals` | same | MIT |
| `pydantic-ai-harness/` (v0.2.0) | pydantic/skills `skills/pydantic-ai-harness` | same | MIT |
| `ai-sdk/` | [vercel/ai](https://github.com/vercel/ai) `skills/ai-sdk` | `d256624504aa3acb4b8fee0789b999809f2da7db` (2026-11-18) | Apache-2.0 — `licenses/vercel-ai-APACHE-2.0.txt` |

Versions at vendoring time: `pydantic-ai-slim` 2.78.0, `pydantic-evals` 2.78.0, `logfire` 6.1.0,
`ai` 7.0.188. The `ai-sdk` skill tells the agent to read the docs bundled in `node_modules/ai/docs`,
so it always matches the installed AI SDK version. To update: re-fetch the directories at a newer commit
and update this table.

## Project rules take precedence

These skills are general-purpose. In this repository, `CLAUDE.md`, the ADRs and the OpenSpec specs win
over any skill instruction. In particular:

- **Logfire auth/projects/tokens/MCP:** do not run `logfire auth`, create or select Logfire projects,
  mint tokens, or configure the Logfire MCP server. The user provides `LOGFIRE_TOKEN` through `.env`;
  telemetry uses `send_to_logfire="if-token-present"`. Content capture stays off by default.
- **Frontend telemetry:** not in scope (no browser Logfire/RUM).
- **AI SDK:** ignore the AI Gateway recommendation and server-side AI SDK model calls. The frontend
  uses only `useChat` + `DefaultChatTransport` against FastAPI (ADR 0005); models are called only by
  the backend through Pydantic AI (ADR 0008).
- **Pydantic AI Harness:** reference only. Its runtime (Coder, workspaces, sandboxes, sub-agents, memory,
  Code Mode, …) is explicitly excluded from v1; adopting any of it needs a requirement and a new ADR.
- **Pydantic AI patterns:** the project uses `NativeOutput` structured output (`PromptedOutput` when
the model profile lacks JSON-schema output), an output validator for
  grounding, no tools, and its own run lifecycle/stream encoder instead of `VercelAIAdapter.dispatch_request`.
