# Development workflow

How every OpenSpec change goes from plan to `main`. Agents and humans follow the same steps.

## One change = one branch = one PR = one session

| Change | Branch | Suggested model / effort |
|---|---|---|
| `foundation` | `feat/foundation` | Sonnet, medium |
| `identity-and-credits` | `feat/auth-credits` | Sonnet, **high** |
| `prospect-agent` | `feat/prospect-agent` | Sonnet, medium |
| `chat-and-artifacts` | `feat/chat-artifacts` | Sonnet, **high** |
| `cv-profile-and-template` | `feat/cv-profile-template` | Sonnet, medium |
| `job-screening` | `feat/job-screening` | Sonnet, medium |
| `tailored-summary` | `feat/tailored-summary` | Sonnet, medium |
| `model-providers` | `feat/model-providers` | Sonnet, medium |
| `workout-tracker` | `feat/workout-tracker` | Sonnet, medium |
| `cv-editing` | `feat/cv-editing` | Sonnet, medium |
| `company-context` | `feat/company-context` | Sonnet, medium |
| `evaluations-and-observability` | `feat/evals-observability` | Sonnet, medium |
| `production-hardening` | `chore/production-hardening` | Sonnet, medium |

Haiku (effort **high**) is an allowed, cheaper alternative for any change; see "Model escalation" below.

## Model escalation and final review

- **Two strikes:** if the implementing model fails twice on the same error (same failing test, same CI
  failure, same runtime bug), switch to Sonnet (`/model`) in the same session and continue. State is in
  `tasks.md` and git, so nothing is lost.
- **Final review, every change:** before archiving, run `/code-review` on the branch diff with **Sonnet
  or Opus** (Opus recommended for `identity-and-credits` and `chat-and-artifacts`), fix the findings, and
  re-run the local checks. A review reads code; it does not replace tests.

## Per-change loop (one blocking CI run)

1. **Start a fresh session** in the repo root. `/model` and `/effort` as above.
2. `/openspec-apply-change <change>` — reads proposal, specs, design and tasks; checks out the branch;
   implements with TDD; ticks each `tasks.md` checkbox **and commits locally** as tasks complete.
   Do not push during implementation.
3. Last tracked task: full local verification (same commands as CI) + final review + fixes.
4. **Archive locally:** `/openspec-archive-change <change>`. This moves `openspec/changes/<change>/` to
   `openspec/changes/archive/<date>-<change>/` and merges its delta specs into `openspec/specs/`.
   Commit `docs(openspec): archive <change>`.
5. **Push once**, `gh pr create` (body template below), `gh pr checks --watch`. If red: fix locally,
   re-run the failing check locally, push, wait again.
6. Squash-merge (`gh pr merge --squash --delete-branch`), then `git switch main && git pull`.
   The CI run on `main` after the merge runs in the background; nobody waits for it, but a red run
   on `main` is fixed immediately.

Archiving is a **local file operation**: it does not talk to GitHub. Doing it before the push means code,
tick-marks and the archived spec reach `main` together in one squash commit, with a single CI run.

## Resuming

Sessions are stateless; the state lives on disk and in git: `tasks.md` checkboxes, local commits, the
branch, the open PR. Local commits exist only on this machine until the single push. To resume an interrupted change, open a new session and run
`/openspec-apply-change <change>` again: it continues from the first unchecked task.
Check progress anytime with `openspec list` or `openspec status --change <change>`.

## Traceability

No GitHub issues are used; the PR is the link between code and spec.

- PR title: `<type>(<change>): <summary>`, e.g. `feat(foundation): backend/frontend skeleton, compose, CI`.
- PR body starts with:

  ```
  OpenSpec change: `<change>` (openspec/changes/archive/<date>-<change>/ after archive)
  Specs: <capabilities touched>
  Verification: <commands run and results; real-model runs with model/tokens/latency>
  ```

- After merge, `git log --grep "(<change>)"` finds the commit; the archived change folder holds the
  proposal, design, specs and completed tasks.

## Secrets and `.env`

- Only the user edits `.env` (root, gitignored). Agents must never read, print, copy or edit it; when a
  value is needed, they ask the user. No OS environment variables are set for the project.
- Claude Code enforces this through deny rules in `.claude/settings.local.json` (local, not committed).
  **Other coding agents do not inherit these rules**: configure the equivalent protection in that agent
  before using it here.
- New or renamed variables go into `.env.example` in the same commit (a test enforces it).

## Working inside OneDrive

The repo stays in its OneDrive folder. To avoid file-lock errors (`EPERM`, `EBUSY`) during
`npm ci`, `uv sync` or Docker builds that write thousands of files:

- pause OneDrive sync while installing dependencies, then resume;
- run backend (`uv`) and frontend (`npm`) installs one after the other, not in parallel;
- if an install fails with a lock/permission error, pause sync and retry before debugging anything else.

## Using another coding agent (e.g. pi, opencode)

Possible for a whole change, never mixed within one change. Before starting:

1. `openspec init --tools <tool-id>` (e.g. `pi`, `opencode`) to install that tool's OpenSpec workflow files
   (in addition to Claude's); commit them.
2. Make sure it reads `AGENTS.md` (which points to `CLAUDE.md` and this file).
3. Configure its own permission rules to deny access to `.env` — Claude Code's deny rules do not apply.
4. The Claude Code plugin `frontend-design` and the Superpowers skills may not load in other agents;
   point the agent at `.claude/skills/<skill>/SKILL.md` manually if it supports skills.

### pi (already configured)

- **OpenSpec skills:** `openspec init --tools claude,pi` puts them in `.agents/skills/`, which pi
  discovers by itself. Start with `/skill:openspec-apply-change <change>`.
- **Other skills:** `.pi/settings.json` points to the Superpowers and library skills in `.claude/skills/`
  (referenced, not copied, so they never drift). `frontend-design` (a Claude Code plugin) is vendored for pi
  in `.pi/skills/frontend-design/` (Apache-2.0, see `.pi/VENDORED-SKILLS.md`).
- **Guard rails:** `.pi/permission-mode.json` is a tighten-only overlay for the `pi-permission-modes`
  extension (installed globally). In every mode it denies `.env` / `.env.*` (except `.env.example`) for the file tools and as a
  bash argument. In `build` and `yolo` it also denies the file tools outside the repo (except pi's own folder) and
  `git push`, `git reset --hard`, `git clean`, `git rebase`, `git branch -D` and `gh pr|repo|api`.
  Docker is allowed (`up`, `build`, `run`, `exec`, `logs`, plain `down`) except anything that deletes:
  `rm`/`rmi`, `<object> rm`, `prune`, `compose rm`, `compose down -v|--volumes|--rmi`. The first start in the folder asks to trust the project: accept it.
- **Limits of YOLO:** YOLO has no OS sandbox. The rules above are a policy on tool calls and command
  tokens, not containment. A script can still read files it does not name on the command line. Build mode adds the
  Windows OS sandbox (alpha, one `/sandbox install` with UAC), but sandboxed commands cannot use Docker
  and new hosts outside the allowlist pause on a prompt.
- **Unattended run:** start PostgreSQL first (`docker compose up -d postgres`), then `pi`, `/perm yolo`,
  `/skill:openspec-apply-change <change>`. pi stops before the final review (AGENTS.md rule 4); then
  continue in Claude Code: `/code-review`, fixes, archive, push.
