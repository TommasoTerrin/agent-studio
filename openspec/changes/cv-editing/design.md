# Design: cv-editing

Context: ADR 0006 (the profile is the source of truth), ADR 0007 (local kit; public profile by default;
private CV is admin-only), ADR 0004 (credits through `CreditService`, idempotent, refunded on failure),
ADR 0008 (model factory). ADR 0009, written in this change, records decisions 1–3 and 6.
Facts checked in the code: `main.py` loads the profile once into `app.state.{profile,evidence_index,
cv_assets}` and hands the same objects to `JobScreeningAgent`; `agent_input_model(...)` freezes
`profile.headline_options` into the agent's input model at construction; `AgentRun.conversation_id` is
NOT NULL and `credit_transactions.run_id` references `agent_runs`; one active run per user is a partial
unique index; `cv.html.j2` has `<title>{{ identity.name }} – CV</title>` and two `.sheet` pages
(`min-height: 296mm`, `.sheet-1 { break-after: page }`); the backend container runs as uid 10001.

## Decisions

### 1. Single source of truth and the live store

The YAML file is the only copy. `app/profile/store.py` adds `ProfileStore` holding one immutable
`LoadedProfile(profile, evidence_index, cv_assets, version, path)`. `app.state.profile_store` replaces
`app.state.profile / evidence_index / cv_assets` (routers read `store.current`). A save builds the new
`LoadedProfile` completely (load, validate, images, assets) and swaps the reference in one assignment;
if anything fails the old one stays. The store lives in `app/profile/` (no DB, no `modules/` import).

`JobScreeningAgent` and the new `CvEditorAgent` receive the **store**, not a profile. `execute()` reads
`store.current` once at its start and uses that snapshot for the whole run (a run in flight keeps its
profile). Because the agent's `input_model` froze `headline_options`, `input_model` becomes a property
that rebuilds the model when the snapshot's version changes (cached per version). Tailoring after an
edit: the existing prompt already omits requirement evidence ids that left the index; the tailor and
Create CV validations use the current headline options. `source_run_id`/`check_source` are unchanged.

### 2. Version token

`version` = the first 12 hex characters of the SHA-256 of the file's bytes. It changes on any change of
the file, including a hand edit outside the app, which is exactly what the optimistic check needs. The
same token is the history snapshot id suffix and the CV title marker. No counter is stored.

### 3. Who can edit, and where

`ProfileAccess` (pure function of the loaded profile and the resolved file path) returns `editable` or a
reason: `synthetic`, `public`, `unsupported_yaml` (anchors, aliases, flow style or several documents), `outside_private` (resolved path, symlinks followed, must have a
directory named `private` whose parent is named `profiles` among its ancestors), `not_writable` (OS
check on the directory). HTTP rules, in this order:

| Caller / state | Response |
|---|---|
| anonymous | 401 (existing) |
| non-admin, profile private (neither synthetic nor public) | 404, as `GET /cv` |
| non-admin, profile synthetic or public | 403 `forbidden` (`require_admin`) |
| admin, profile not editable | `GET` editor state 200 with `editable:false` and `reason`; any write or preview or proposal → 409 `profile_read_only` |
| admin, editable | 200 |

### 4. Editable subset and the merge into the YAML tree

The editor works on `EditableProfile` (a Pydantic model): `identity.headline`, `headline_options`,
`summary`, `experience`, `education`, `languages`, `skill_groups`, `projects`, `practices`, each with
its schema limits. Not editable from the UI: `metadata` (except `retired_ids`, written by code),
`language`, `labels`, `identity.name/photo/contacts`. Item `id`s are optional on input: absent means
new item; present must exist in the current file, else 422.

`prepare_edit(current_yaml_tree, current_profile, draft) -> Prepared` is the one function used by
preview, save and restore:
1. assign ids to new items (decision 5) and compute `retired_ids` (ids present now, absent in draft,
   plus the old `retired_ids`);
2. build the full candidate `Profile` (current non-editable parts + draft) and validate it with
   `Profile.model_validate` — same validators as startup, plus "no live id is in `retired_ids`";
   image paths are checked with the existing confinement;
3. merge the candidate into a deep copy of the `ruamel` round-trip tree: mappings update key by key in
   place (existing keys keep order and comments; new keys append in the schema's field order); lists of
   identified items (experience, projects, skill groups, details) match by `id`, keep the matched
   node (and its comments), append new nodes and drop removed ones, and take the draft's order; lists
   without ids (education, languages, headline options, practices items, skill items) are updated by
   position, replacing scalars in place. Comments attached to a deleted node go with it;
4. return the candidate `Profile`, the merged tree, the list of changes
   (`{path, label, before, after}` for display) and the new ids.

`education[].badge` travels with each education item unchanged (the editor never shows it) and passes
the same path confinement. The result of step 3 is re-parsed and re-validated before any write, so a
merge bug can never write an invalid file.

### 5. Ids

Details: `<parent id>.d<N>` with `N` = 1 + the highest numeric suffix among live and retired details of
that parent. Parents: `exp-`/`proj-`/`skill-` + a kebab slug of org+role / name / label (≤ 40 chars,
ASCII, `[a-z0-9-]`), and `-2`, `-3`… when taken by a live or retired id. Ids are never edited or
renumbered; reordering changes list position only. Deleting an item with details retires the item id
and every detail id. Moving a detail to another parent is not offered (id prefix rule); the editor
offers delete + create. `retired_ids` is an optional `Metadata` field (list, max 1000, default empty)
in the YAML itself — it survives history pruning and travels with the file; the schema version stays 2.
A history snapshot restored later keeps current `retired_ids` as a union with the snapshot's.

### 6. Writing, history and reload

`ProfileWriter.save(prepared, base_version)` under one `asyncio.Lock` (single backend process; the
volume is local):
1. read the file bytes, compute its version; ≠ `base_version` → 409 `profile_conflict` carrying the
   current version, nothing written;
2. copy the current bytes to `private/history/<profile stem>/<UTC timestamp>-<version>.yaml`
   (the "version" there is the version being replaced; the history folder is under the writable mount
   and already gitignored via `backend/profiles/private/`);
3. dump the merged tree to a temp file in the same directory (`os.replace` is atomic on one volume),
   then `os.replace` it over the profile; newline style (LF/CRLF) and the final newline of the original
   are kept;
4. prune the history to `PROFILE_HISTORY_KEEP` (default 30, min 5) newest snapshots;
5. build and swap in the new `LoadedProfile`; return its version.
A failure before step 3's replace leaves the original untouched; a failure after it (reload) is
reported and the next request reloads from disk (the file is already valid, it was validated first).
The profile directory also gets a `.lock`-free design: the version check plus the lock is the only
concurrency control; a hand edit during step 1–3 is a documented race of milliseconds.

Restore: `POST` with a snapshot id loads that snapshot through the same `load + validate` path (a snapshot
that no longer validates → 422 `snapshot_invalid`), computes `retired_ids` union, and saves it as a
normal new version (so restore is itself in the history). Images are not versioned (documented).

### 7. ruamel.yaml everywhere

`YAML(typ="rt")` for reading and writing, `preserve_quotes=True`, wide `width`, indentation matched to
the committed files. The loader converts the round-trip tree to plain `dict/list/str/int/bool/None`
before `Profile.model_validate`. A golden test proves "load then dump without edits is byte-identical"
for `TEMPLATE.yaml`, the synthetic and the public profile. Before PyYAML is removed, a one-off test
proves that the committed profiles validate to equal `Profile` objects under both parsers (YAML 1.1 vs
1.2 differences: `yes/no/on/off`, octal and sexagesimal numbers, bare dates). Error messages keep
the existing rule: position and problem only, never the profile line (`_yaml_where` becomes a ruamel
`MarkedYAMLError` mapping). Tests, `cli.py` and `validate-profile` use the same loader helper
(`load_yaml_text`) instead of importing a YAML library themselves.

### 8. AI proposals reuse the run machinery

A proposal is an agent run, so debit, refund, idempotency, the active-run guard and restart recovery
come for free (ADR 0004). Because `agent_runs.conversation_id` is NOT NULL, each admin gets one hidden
conversation per `cv-editor` agent, created on first use and excluded from the conversation list
(filter on `agent_id`). No new table, no change to the credit ledger.

- Agent id `cv-editor`, registered next to Job Screening; input `{kind: "rewrite", target:
  {type: "summary"} | {type: "experience", id} | {type: "project", id}, instruction?: ≤300 chars,
  base_version}`. `credit_cost_for` = `CREDITS_CV_EDIT_COST` (default 1, `ge=1`). `requires_admin` is
  true; the endpoint also refuses a read-only profile (409) before the run is created.
- `POST /api/v1/profile/proposals` finds or creates the conversation and calls `RunService.start`;
  response as for any run (`run_id`). The page polls `GET /api/v1/runs/{id}` (1 s, until
  `succeeded`/`failed`); no new streaming code. Existing error codes apply (402, 409
  `run_in_progress`, failure codes of `agent_*`).
- The proposal is `run.output`: `{target, base_version, before, text, why: [{sentence, evidence:
  [{id, kind, label}], dropped_ids}], words, chars}`. It is shown as a card, never persisted into the
  profile. If `base_version` differs from the current version when the card is shown or accepted, the
  card says it is outdated and **Accept** is disabled (the user asks again).
- Allowed evidence = the target item's own id and detail ids (for the summary: every id of the profile).
  The model sees only: identity name and headline, the target item (all printed fields and details),
  and for the summary the whole profile JSON as the existing `profile_block` renders it. Never the
  other items' details for an item rewrite.
- Code validators (`check_rewrite`, pure, in `agents/cv_editor/grounding.py`): hard — text non-blank
  and within the schema limit of the target (description ≤ 900 chars; summary ≤ 90 words and 650
  chars); every sentence cites at least one allowed id; **every number token (digits, years, %) in the
  proposal appears in the allowed source text** (item fields + details + profile facts for the
  summary); soft — unknown ids are dropped and recorded. Hard problems go back to the model while
  retries remain (2) and then fail the run as `agent_output_invalid`, refunded; the unit-test matrix
  mirrors `tailoring/grounding.py`. No keyword filter, as in tailoring: the user reviews the diff and
  the cited evidence.
- Offline model for `AGENT_MODEL=test`: deterministic rewrite built from the item's own text and
  details, valid by construction (like `tailoring/offline.py`). Tests never call a real LLM.
- Profile text, instruction and outputs are never logged (CLAUDE.md); error messages name the field,
  never the text.

### 9. Preview, diff and the two-page warning

`POST /api/v1/cv/preview {draft}` runs `prepare_edit` and `render_cv` (no write, no credit) and returns
`{html, changes, new_ids, version}`; same visibility rules as decision 3. The page shows "Current"
(`GET /api/v1/cv`) and "After this edit" (the draft HTML) side by side or toggled, plus the changes
list. Draft HTML goes into a script-less sandboxed `srcdoc` iframe with `allow-same-origin` (as the
existing frame) and is never inserted into the page DOM.

Overflow: the CV renders one `.sheet` per page with `min-height: 296mm`; an overflowing page grows
taller than that and the browser prints a third page. The page measures the frame's document
(`sheet.getBoundingClientRect().height` against a probe element sized `296mm`, tolerance 1 px; more
than two sheets also counts) after load, in the current and in the draft preview, and shows a warning
naming the sheet that overflows. The measuring function is pure over a `Document` so it can be tested
with a crafted HTML in Playwright. Saving is **not** blocked by the warning (the user may be mid-edit);
the README explains it. Server-side measurement is impossible without a browser (server-side PDF is
excluded).

### 10. CV version marker

`render_cv(..., version: str | None = None)`: when given, `<title>` becomes
`{name} – CV · {version}` (the browser's default PDF file name); nothing visible changes and output stays
byte-identical for equal inputs. `GET /cv` and the preview pass the store's version; tailored CV artifacts
pass the version of the snapshot their run used. The CLI `render-cv` passes the file's version.
Without a version (tests, existing calls) the title is unchanged.

### 11. Docker and permissions

Compose keeps `./backend/profiles:/app/profiles:ro` and adds a second, nested bind mount
`./backend/profiles/private:/app/profiles/private` (read-write). The backend's uid 10001 must be able
to write there: no problem on Docker Desktop for Windows/macOS; on Linux hosts the README says to
`chmod -R a+rwX backend/profiles/private` (or chown to 10001). The README's "Use your own profile"
already has the owner create `profiles/private/`; a missing host folder would otherwise be created
root-owned by Docker. `not_writable` (decision 3) turns a permission failure into a clear read-only
reason instead of a 500. The profile photo and badges stay beside the profile file (same mount).

## Risks / trade-offs

- **Comment preservation is best effort across merges** (decision 4): deleted nodes lose their
  comments; unusual YAML layouts (anchors, flow style, multi-document) are not guaranteed; the golden
  no-op test and a "key order and comments survive an edit" test cover the committed layouts. An
  anchor/alias in a private profile is rejected by the editor with a clear error (read-only reason
  `unsupported_yaml`), the file is untouched.
- **OneDrive**: the repo lives in OneDrive; `os.replace` over a synced file is fine but sync may briefly
  lock it; the writer retries the replace 3 times (50 ms) before failing with a clear error.
- **Hidden conversation** is a small compromise that avoids a new table and a second credit path;
  revisit if a non-chat agent ever needs more runs without conversations.
- Two proposals cannot run at once (one active run per user): intended.
