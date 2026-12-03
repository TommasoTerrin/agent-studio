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
   outside the repository. If PostgreSQL is not reachable, start it with `docker compose up -d postgres`
   (Docker may be used freely, but never delete containers, images, volumes or networks). If a task needs a secret the `.env` does not provide, stop and leave a note in the
   last commit message instead of working around it.
