# AGENTS.md

Instructions for any coding agent working in this repository.

1. Read [`CLAUDE.md`](CLAUDE.md) — project purpose, architecture rules, commands, security and testing rules
   (they apply to every agent, not only Claude Code).
2. Follow [`docs/development-workflow.md`](docs/development-workflow.md) — one OpenSpec change per
   branch/PR/session, archive before merge, traceability, secrets policy.
3. Never read, print, copy or edit `.env`. Ask the user for any secret value.
4. **Unattended runs (e.g. pi in YOLO/Build mode):** implement the change's tasks and commit locally after
   each one. Stop before the final review: do not push, open PRs, merge, archive, rebase, reset or delete
   branches; the user runs `/code-review`, the archive and the push in Claude Code. Never work on files
   outside the repository. Docker may be used freely, but never delete containers, images, volumes or networks.
   **Integration tests and migrations use the test database, never `.env`**: container
   `agent-studio-test-db` (start it with `docker start agent-studio-test-db` if stopped) on port 5433, with the
   same non-secret values as CI. From `backend/`:
   `export POSTGRES_HOST=localhost POSTGRES_PORT=5433 POSTGRES_USER=agent_studio POSTGRES_PASSWORD=ci-not-a-secret POSTGRES_DB=agent_studio JWT_SECRET_KEY=ci-not-a-secret`
   then `uv run alembic upgrade head` and `uv run pytest -m integration`.
   If `uv` fails with "Access denied" (OneDrive file lock), retry once before debugging. If a task needs a secret the `.env` does not provide, stop and leave a note in the
   last commit message instead of working around it.
