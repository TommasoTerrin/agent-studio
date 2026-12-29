# Tasks

Branch `feat/cv-editing` (already created). Read proposal.md, design.md (decision numbers below refer
to it) and the four delta specs (`profile-editing`, `cv-edit-proposals`, `candidate-profile`,
`cv-document`) before starting. Work from `backend/` unless a path says otherwise.
**After each task: run the check it names, tick its box, and commit locally** with a conventional
commit, e.g. `feat(cv-editing): ruamel loader (1.2)`. Never push. Start at 1.1. Never run section 7.

Rules for every task:
- Use the `test-driven-development` skill for every task marked TDD (write the failing test first).
- Load the `building-pydantic-ai-agents` skill before writing Pydantic AI code (task group 5) and check
  every class and argument against the installed package under `.venv/Lib/site-packages/pydantic_ai/`.
  Load `frontend-design` before UI work and `ai-sdk` only if you touch the chat code (you should not).
  For `ruamel.yaml` APIs read the installed package source (`.venv/Lib/site-packages/ruamel/yaml/`) and
  never write them from memory.
- Unit checks: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest -m "not integration"`.
  Check import order carefully (CI's ruff flagged an unsorted import a local run missed once).
- Integration checks: the test database (port 5433, `export POSTGRES_HOST=localhost POSTGRES_PORT=5433 POSTGRES_USER=agent_studio POSTGRES_PASSWORD=ci-not-a-secret POSTGRES_DB=agent_studio JWT_SECRET_KEY=ci-not-a-secret` in the same shell, never `.env`), then `uv run alembic upgrade head && uv run pytest -m integration`.
- **No real model call anywhere**: `TestModel`/`FunctionModel`, `ALLOW_MODEL_REQUESTS = False`
  (`tests/agents/conftest.py` already sets it), `AGENT_MODEL=test`.
- **Secrets**: never read, print or edit `.env`; never set OS environment variables.
- **Private data**: never open anything under `backend/profiles/private/` or `*.private.*`. Editing tests
  work on copies of `profiles/example.synthetic.yaml` written under `tmp_path/profiles/private/`
  (flip `metadata.synthetic` to `false` in the copy so the profile counts as private) and never write
  a committed file; add a guard test that the three committed profiles are byte-identical after the
  editing test-suite ran (compare their SHA-256 before and after in a session fixture).
- Import boundaries (`tests/test_import_boundaries.py`): `app/profile/` imports no DB and no
  `modules/`; `agents/` never imports `modules/`; only `agents/model_factory.py` knows providers.

## 1. YAML library and the decision record

- [x] 1.1 ADR `docs/adr/0009-profile-editing-and-versioning.md` "Profile editing and versioning"
  (Status Accepted, Date today, Context / Decision / Alternatives / Consequences). Cover: the YAML file
  is the single source of truth and the CV/screening/tailoring always render or read the saved file,
  nothing is parsed back from HTML or PDF; write-back with `ruamel.yaml` round trip (comments, order,
  formatting); history snapshots in the gitignored `profiles/private/history/` with retention; only the
  administrator and only private-folder profiles write (committed twins never change); optimistic
  version check; `metadata.retired_ids` for never-reused ids; one YAML library for reading and writing
  (YAML 1.2 semantics) and why PyYAML goes; why not a database copy (two sources of truth, sync, and the
  public/private twin rule) and why not a diff-based editor of the raw text; AI proposals as runs
  (hidden conversation, credits through the existing path); two pages stay (template out of scope).
  Add it to `docs/adr/README.md` ("Accepted, amends 0007 for the 'profile is not editable' consequence").
  Verify: `git grep -n "0009" -- docs` shows the ADR and the index line; links resolve.
- [x] 1.2 One-off equivalence proof (design decision 7), before any code change: add `ruamel.yaml` to
  `backend/pyproject.toml` (`uv add ruamel.yaml`, keep `pyyaml` for now) and write
  `tests/profile/test_yaml_equivalence.py`: for `TEMPLATE.yaml`, `example.synthetic.yaml` and
  `tommaso-terrin.public.yaml`, `Profile.model_validate(<PyYAML safe_load>) == Profile.model_validate(<ruamel round-trip converted to plain data>)`.
  Run it; if it fails, stop and report the differing field instead of working around it. Verify: the test
  passes (this file is deleted in 1.4).
- [x] 1.3 TDD loader on ruamel (design decision 7): new `app/profile/yaml_io.py` with `load_yaml_text(text)`
  (round-trip tree), `to_plain(tree)` (plain dict/list/str/int/float/bool/None, no ruamel subclasses) and
  `dump_yaml(tree, newline)`; `loader.py` uses them and maps ruamel's `MarkedYAMLError` to
  "line L, column C: problem" **without the offending line**. Tests (`tests/profile/test_yaml_io.py`,
  `test_loader.py` updated): golden no-op round trip is byte-identical for the three committed profiles
  (`test_roundtrip_is_byte_identical`), YAML 1.2 words (`no`, `yes`, `on` stay strings:
  `test_yaml12_boolean_words_are_strings`), CRLF input stays CRLF, error text contains line and column
  and none of the file's text (`test_syntax_error_names_position_only`), anchors/aliases are detected
  (`test_anchor_detection` → a helper `has_unsupported_yaml(tree)` used by decision 3). Verify: unit checks green.
- [x] 1.4 Remove PyYAML (design decision 7): replace `import yaml` in `tests/agents/test_screening_prompt.py`,
  `tests/integration/test_cv_api.py`, `tests/integration/test_tailoring.py`, `tests/profile/test_cli_profile.py`,
  `tests/profile/test_cv_render.py` with `load_yaml_text`/`to_plain`; fix the fake-import example in
  `tests/test_import_boundaries.py` (use another module name, keep its intent); `cli.py` already goes
  through the loader. Delete `test_yaml_equivalence.py`. Remove `pyyaml` and `types-pyyaml` from
  `pyproject.toml` and run `uv lock && uv sync`. Verify: `git grep -n "import yaml\|from yaml\|pyyaml" -- backend` is empty;
  `uv run pyright` reports **0 errors, 0 warnings** (read the summary line and paste it in the commit
  message); unit and integration checks green.

## 2. Profile model, ids and the live store

- [x] 2.1 TDD `metadata.retired_ids` (spec candidate-profile "Retired ids"): optional `list[ItemId | DetailId]`,
  default `[]`, `max_length=1000`, validator "a live id is also retired" naming the id, in `app/profile/schema.py`.
  Document the field in `profiles/TEMPLATE.yaml` as a commented example and keep `tests/profile` green
  (`TEMPLATE.yaml` must still validate). Tests in `tests/profile/test_schema.py`:
  `test_retired_ids_default_empty`, `test_live_id_in_retired_is_rejected`, `test_older_profile_without_field_loads`.
  Verify: unit checks green.
- [x] 2.2 TDD id generator (design decision 5, spec "Generated, stable ids"): `app/profile/editing/ids.py` with
  `new_detail_id(parent, live, retired)` and `new_parent_id(kind, label, live, retired)` (slug ASCII
  kebab ≤ 40, numeric suffix on collision). Pure functions. Tests (`tests/profile/test_ids.py`):
  `test_detail_is_one_above_highest_live_or_retired`, `test_deleted_detail_number_not_reused`,
  `test_parent_slug_and_collision_suffix`, `test_retired_parent_id_not_reused`, `test_non_ascii_label_slug`,
  `test_generated_ids_match_schema_patterns` (every generated id passes `ItemId`/`DetailId`).
  Verify: unit checks green.
- [x] 2.3 TDD `ProfileStore` and version (design decisions 1, 2): `app/profile/store.py` with
  `LoadedProfile(profile, evidence_index, cv_assets, version, path)`, `file_version(bytes)` (first 12 hex
  chars of SHA-256), `ProfileStore.load(path)` and `ProfileStore.reload()` that builds a complete new
  `LoadedProfile` before swapping and keeps the old one on any error. Tests
  (`tests/profile/test_store.py`): `test_version_changes_with_any_byte`, `test_reload_swaps_atomically`,
  `test_failed_reload_keeps_previous` (corrupt the temp copy), `test_snapshot_is_immutable`.
  Verify: unit checks green.
- [x] 2.4 Wire the store into the app (design decision 1): `main.py` creates `app.state.profile_store`
  (fails fast as today) and drops `app.state.profile/evidence_index/cv_assets`; update `api/v1/cv.py`,
  `api/v1/profile.py` and every other reader (`git grep -n "state.profile\|state.cv_assets\|state.evidence_index" -- app tests`);
  `JobScreeningAgent` takes the store, reads `store.current` once at the start of `execute()` and uses that
  snapshot for the whole run, and its `input_model` becomes a cached property rebuilt when the version
  changes (the headline options come from the current snapshot); `requires_admin` and
  `check_source` read the current snapshot. Keep behaviour identical for an unedited profile. Tests:
  existing suites unchanged plus `tests/agents/test_screening_definition.py::test_input_model_follows_headline_options_after_reload`
  and `::test_execute_uses_the_snapshot_it_started_with` (swap the store mid-run with a `FunctionModel` that
  awaits an event; the report cites the old labels). Verify: unit and integration checks green.

## 3. Write-back, history and restore (all in `app/profile/editing/`, no DB)

- [x] 3.1 TDD access rules (design decision 3): `access.py` `profile_access(profile, path) -> Editable | ReadOnly(reason)`
  with reasons `synthetic`, `public`, `unsupported_yaml`, `outside_private`, `not_writable`
  (`outside_private`: resolved path has an ancestor directory named `private` whose parent is named
  `profiles`; symlinks are followed). Tests (`tests/profile/test_access.py`): one per reason plus
  `test_symlink_out_of_private_is_rejected`, `test_private_copy_is_editable`, `test_reason_priority`
  (synthetic/public win over path). Verify: unit checks green.
- [x] 3.2 TDD editable models and `prepare_edit` validation (design decision 4, steps 1–2): `models.py` with
  `EditableProfile` (and per-item draft models with optional `id`), `prepare_edit(...)` computing new ids,
  `retired_ids`, the full candidate `Profile` and 422-style problem list (`loc`, `msg`). Tests
  (`tests/profile/test_prepare_edit.py`): `test_unknown_id_is_rejected`, `test_new_items_get_ids`,
  `test_deleted_items_and_details_are_retired`, `test_headline_must_be_an_option`,
  `test_limits_use_the_schema` (13 experiences, 11 details, summary 91 words),
  `test_non_editable_fields_rejected` (contacts, photo, metadata), `test_public_profile_rules_still_apply`,
  `test_restored_live_id_that_is_retired_is_rejected`. Verify: unit checks green.
- [x] 3.3 TDD merge into the round-trip tree (design decision 4, step 3) in `merge.py`. Tests on small fixtures
  and on a copy of the synthetic profile with comments added (`tests/profile/test_merge.py`):
  `test_unchanged_draft_is_byte_identical`, `test_edit_summary_changes_only_that_text`,
  `test_comments_and_key_order_survive`, `test_reorder_moves_comments_with_items`,
  `test_deleted_item_removes_its_comments_only`, `test_new_item_appended_in_schema_field_order`,
  `test_positional_lists_update_in_place` (education, languages, headline options),
  `test_merged_text_revalidates` (the merged tree is dumped, re-parsed and equals the candidate `Profile`;
  a deliberately broken merge function makes the save abort before writing — simulate with a monkeypatch).
  Also the `changes` list (`{path, label, before, after}`): `test_changes_list_has_one_entry_per_changed_field`.
  Verify: unit checks green.
- [x] 3.4 TDD writer, history and conflicts (design decision 6, spec "Atomic, format-preserving save with
  history", "Versions and conflicts") in `writer.py` and `history.py`: `ProfileWriter.save(prepared, base_version)`
  under an `asyncio.Lock`; snapshot name `<UTC timestamp>-<replaced version>.yaml` under
  `history/<profile stem>/`; `PROFILE_HISTORY_KEEP` retention; temp file in the same directory +
  `os.replace` with 3 retries of 50 ms; keeps LF/CRLF and the final newline; reload through the store.
  Settings: add `profile_history_keep: int = Field(default=30, ge=5)` and document `PROFILE_HISTORY_KEEP`
  in `.env.example` in the same commit (`tests/test_env_example.py` enforces it). Tests
  (`tests/profile/test_writer.py`): `test_save_writes_snapshot_then_new_file`,
  `test_stale_version_conflicts_and_writes_nothing`, `test_hand_edit_between_load_and_save_conflicts`,
  `test_failed_replace_leaves_original_and_no_temp_file` (monkeypatch `os.replace`),
  `test_retention_keeps_newest_n`, `test_crlf_is_preserved`, `test_concurrent_saves_one_wins`
  (two coroutines with the same base version: exactly one succeeds), `test_save_reloads_the_store`,
  `test_saved_file_loads_with_the_normal_loader`, `test_history_folder_is_gitignored`
  (`git check-ignore` on a path under `profiles/private/history/`). Verify: unit checks green.
- [x] 3.5 TDD history listing and restore (design decision 6, spec "History and restore"): `history.list()`
  (timestamp, version, current flag), `history.read(id)` (plain profile + validation status),
  `restore(snapshot_id, base_version)` = load snapshot through the normal loader, validate, union the
  current `retired_ids`, save as a new version. Tests (`tests/profile/test_restore.py`):
  `test_restore_creates_a_new_version_and_snapshot`, `test_restore_can_be_undone`,
  `test_unknown_snapshot`, `test_snapshot_invalid_under_current_schema` (write a snapshot with an
  extra field → `snapshot_invalid`), `test_retired_ids_are_merged_on_restore`,
  `test_restore_conflicts_on_stale_version`, `test_snapshot_id_cannot_escape_the_history_folder`
  (`../x`, absolute paths). Verify: unit checks green.

## 4. HTTP API and the CV version marker

- [x] 4.1 TDD version in the CV title (design decision 10, spec cv-document "Version marker"): `render_cv(..., version=None)`;
  template title `{{ identity.name }} – CV{% if version %} · {{ version }}{% endif %}` (autoescaped);
  `GET /cv` passes `store.current.version`; tailored CV artifacts (`definition.py::_render_cv`) pass the
  version of the snapshot the run uses; CLI `render-cv` passes the file's version. Tests in
  `tests/profile/test_cv_render.py`: `test_title_carries_version`, `test_no_version_keeps_title`,
  `test_body_is_identical_with_and_without_version` (strip `<title>` and compare),
  `test_render_is_byte_identical_for_same_version`. Verify: unit checks green; `tests/integration/test_cv_api.py` still green.
- [x] 4.2 TDD editor state and permissions (design decision 3, spec "Only an administrator edits"):
  `GET /api/v1/profile/edit` returns `{editable, reason, version, profile (EditableProfile), limits, history}`;
  routers stay thin, logic in `app/modules/cv_editing/service.py`. Integration tests
  (`tests/integration/test_profile_edit_api.py`, real PostgreSQL, settings override with a private copy
  in `tmp_path/profiles/private/`): `test_anonymous_401`, `test_non_admin_private_profile_404`,
  `test_non_admin_public_profile_403`, `test_admin_public_profile_is_read_only_with_reason`,
  `test_admin_private_copy_is_editable`, `test_outside_private_is_read_only`,
  `test_invalid_yaml_error_has_no_profile_text`. Verify: integration checks green.
- [x] 4.3 TDD preview and save endpoints (specs "Before/after preview", "Atomic, format-preserving save",
  "Versions and conflicts", "Live reload"): `POST /api/v1/cv/preview` → `{html, changes, new_ids, version}`
  with the CV security headers' counterpart (JSON body, no HTML sniffing), `PUT /api/v1/profile`
  `{base_version, draft}` → `{version}`; error codes 422 `profile_invalid` (list of `{loc, msg}`), 409
  `profile_conflict` (+ current version), 409 `profile_read_only`. Integration tests:
  `test_preview_writes_nothing`, `test_save_then_cv_shows_new_text_and_new_title_version`,
  `test_save_with_stale_version_is_409_and_file_untouched`, `test_invalid_draft_422_field_paths`,
  `test_preview_and_save_assign_the_same_ids`, `test_read_only_profile_file_bytes_unchanged`,
  `test_committed_profiles_unchanged_after_suite` (the SHA-256 guard from the rules above),
  `test_run_in_flight_keeps_its_snapshot` (start a screening with the `test` model and a gate, save,
  release, check the report labels), `test_tailor_after_edit_deleting_cited_experience_succeeds`,
  `test_create_cv_rejects_removed_headline_option`. Verify: integration checks green.
- [x] 4.4 TDD history endpoints (spec "History and restore"): `GET /api/v1/profile/history`,
  `GET /api/v1/profile/history/{id}` (snapshot as `EditableProfile` plus `changes` against current),
  `POST /api/v1/profile/restore {base_version, snapshot_id}`; 404 `snapshot_not_found`, 422
  `snapshot_invalid`, 409 conflict. Integration tests: `test_history_lists_snapshots_newest_first`,
  `test_restore_roundtrip_through_api`, `test_unknown_snapshot_404`, `test_snapshot_view_shows_changes`,
  `test_non_admin_cannot_read_history`. Verify: integration checks green.

## 5. AI proposals (load `building-pydantic-ai-agents` first)

- [x] 5.1 TDD settings and agent skeleton (design decision 8): `credits_cv_edit_cost: int = Field(default=1, ge=1)`
  (`CREDITS_CV_EDIT_COST`, documented in `.env.example` in the same commit); package
  `app/agents/cv_editor/` with `schemas.py` (input: `kind="rewrite"`, target union
  `summary | experience(id) | project(id)`, `instruction ≤ 300`, `base_version`; model output
  `RewriteOutput{sentences: [{text, evidence_ids}]}`; persisted `RewriteProposal{target, base_version,
  before, text, why, words, chars}`), `definition.py` (`CvEditorAgent`: id `cv-editor`, `credit_cost_for`,
  `requires_admin → True`, `conversation_title`, reads the store snapshot at the start of `execute`),
  registration in `main.py`. The agent catalogue endpoint and the conversation list hide `cv-editor`
  (design decision 8: filter on `agent_id`). Tests: `tests/agents/test_cv_editor_definition.py`
  (`test_cost_comes_from_settings`, `test_requires_admin`, `test_invalid_target_is_invalid_source`-style
  422 for an unknown id), `tests/integration/test_cv_editor_hidden.py`
  (`test_conversation_list_hides_cv_editor`, `test_agent_catalogue_hides_cv_editor`). Verify: unit and integration checks green.
- [x] 5.2 TDD prompt and grounding validators (design decision 8, specs "Only the item's own evidence", "Code validates the proposal"):
  `prompt.py` (item rewrite sees only name/headline, the item and its details; summary sees the whole
  `profile_block`; instruction and texts through `neutralise`), `grounding.py` `check_rewrite(output, allowed_ids, limits, source_text)`
  returning hard/soft problems (blank, limit, sentence without allowed id, number token not in source,
  unknown/not-allowed ids dropped), `ground_rewrite(...)` building the `RewriteProposal`, `instructions.md`.
  Tests (`tests/agents/test_cv_editor_grounding.py`, `test_cv_editor_prompt.py`, mirroring
  `test_tailoring_grounding.py`): `test_other_item_id_is_dropped_not_allowed`, `test_sentence_with_only_foreign_ids_is_hard`,
  `test_invented_number_is_hard` (40%, 2019, 10), `test_numbers_in_source_are_allowed`,
  `test_description_limit_900`, `test_summary_limits_90_words_650_chars`, `test_blank_text_is_hard`,
  `test_prompt_has_no_foreign_details`, `test_prompt_neutralises_instruction_markup`,
  `test_message_lists_every_offending_id_and_number`. Verify: unit checks green.
- [x] 5.3 TDD agent, runner and offline model (decision 8; copy the structure of `tailoring/agent.py`,
  `runner.py`, `offline.py`, including the `NativeOutput`/`PromptedOutput` twins from ADR 0008, 2 output
  retries, request limit 4): tests (`tests/agents/test_cv_editor_agent.py`): `test_retry_on_invented_number_then_success`,
  `test_gives_up_after_three_attempts_with_agent_output_invalid`, `test_prompted_agent_applies_same_rules`,
  `test_offline_model_is_valid_and_deterministic` (synthetic profile, every experience and project and the
  summary), `test_no_real_model_request_is_made`. Verify: unit checks green.
- [x] 5.4 TDD start endpoint and hidden conversation (design decision 8): `POST /api/v1/profile/proposals`
  `{target, instruction?, base_version}`: refuses a read-only profile (409 before anything is persisted),
  a stale `base_version` (409 `profile_conflict`), unknown target (422 `invalid_target`); finds or creates the
  administrator's `cv-editor` conversation and starts the run through `RunService.start`; response
  carries `run_id`. `GET /api/v1/runs/{id}` already serves the result. Integration tests
  (`tests/integration/test_cv_edit_proposals.py`): `test_debit_one_credit`, `test_failure_refunds_exactly_once`
  (output always invalid → `agent_output_invalid`, ledger has one `run_debit` and one `run_refund`, wallet equals
  ledger sum), `test_insufficient_credits_402_persists_nothing`, `test_run_in_progress_409`,
  `test_read_only_profile_409_no_debit`, `test_non_admin_404_no_debit`, `test_unknown_target_422_no_debit`,
  `test_stale_version_409_no_debit`, `test_proposal_never_writes_the_profile` (file bytes and version
  unchanged after a succeeded run), `test_second_request_reuses_the_hidden_conversation`,
  `test_idempotent_refund_on_recovery` (a `running` run recovered at startup is refunded once).
  Verify: integration checks green.
- [x] 5.5 Extend the TDD security tests for the proposals: `test_injection_in_instruction_cannot_unlock_foreign_evidence`,
  `test_no_profile_text_in_error_message_or_logs` (capture logs at DEBUG during a failing run and assert
  none of the profile's summary text appears). Verify: unit and integration checks green.

## 6. Frontend, Docker, docs and verification (from `frontend/` for 6.1–6.3)

Load `frontend-design` and follow the visual identity in CLAUDE.md (warm paper, ink text, one deep-teal
accent, serif display + clean sans; no purple gradients, robot imagery or decorative AI effects).
Reuse the existing `components/ui` primitives; no new state-management library. The page stays a server
component that fetches `/api/v1/profile/edit`; the editor is a client component under
`src/components/cv/editor/`. All requests go through the same-origin proxy.

- [x] 6.1 Editor shell and manual editing: sections (Headline & options, Summary, Experience, Projects,
  Skills, Education, Languages, Practices) each with create / edit / delete / move up / move down,
  hidden details as a nested list per item, character and word counters with the schema limits,
  per-field errors mapped from the server's `profile_invalid` paths, ids shown as read-only chips,
  a "Preview changes" action calling `POST /api/v1/cv/preview` that shows Current vs After (script-less
  sandboxed iframes, `srcdoc` for the draft, never inserted into the DOM) and the changes list, a
  **Save** button enabled only after a successful preview of the same draft, 409 conflict handling
  ("the profile changed; reload") and read-only mode with the reason and a link to the README section
  "Use your own CV". Verify: `npm run lint && npm run typecheck && npm run build`; manual check against
  `docker compose up --build` with `AGENT_MODEL=test` and a **copy** of the synthetic profile placed in
  `backend/profiles/private/` flipped to non-synthetic (delete the copy afterwards).
- [x] 6.2 Proposal card: "Rewrite with AI" on summary, experience and project items with an optional
  instruction; polls `GET /api/v1/runs/{id}` every second until it ends; card with current text, word-diff
  of the proposal, why table (sentence → evidence id and label, dropped ids noted), cost, **Accept**,
  **Edit then accept**, **Reject**; outdated state disables Accept; failures show the server message and
  "credit refunded". Accept/edit only change the draft. Verify: lint, typecheck, build; manual check with
  `AGENT_MODEL=test`.
- [x] 6.3 History and the two-page warning: history drawer (list, view snapshot with its changes against the
  current profile, **Restore** with confirmation, conflict handling); `measureSheets(document)` pure
  function (design decision 9; 296 mm probe, 1 px tolerance, more than two sheets counts) used for the
  current and the draft preview, warning text "The CV is longer than two pages (page N overflows)" that
  does not block Save. Playwright test `frontend/e2e/cv-overflow.spec.ts` that routes `/api/v1/cv` to a
  crafted overflowing HTML and to a normal one and asserts the warning appears and disappears; a second
  test asserts the read-only page for the committed public profile (no Save, README link). Verify:
  `npm run lint && npm run typecheck && npm run build`; `npx playwright test` against the compose stack.
- [x] 6.4 Docker (design decision 11): `docker-compose.yml` keeps `./backend/profiles:/app/profiles:ro` and adds
  `./backend/profiles/private:/app/profiles/private` read-write; comment explaining why. Verify:
  `docker compose config` (never prints `.env`: run it with `--no-interpolate` or inspect the services
  block only) shows both mounts; with a private profile under `backend/profiles/private/`
  the backend container can write there (`docker compose exec backend sh -c "touch profiles/private/.w && rm profiles/private/.w"`)
  and cannot write elsewhere in `profiles/` (the same command in `profiles/` fails). A test
  `tests/test_compose_profiles_mount.py` parses `docker-compose.yml` and asserts exactly these two mounts.
- [x] 6.5 Docs: CLAUDE.md (one-paragraph product description mentions editing and versioning; change order
  `… model-providers` → `cv-editing` → `company-context`; branch list `feat/cv-editing`; Where-things-live
  row for `backend/app/profile/editing`), `docs/development-workflow.md` table row
  `cv-editing | feat/cv-editing | Sonnet, medium` before company-context, `docs/architecture.md` (store, editing
  package, hidden conversation and the `cv-editor` agent in the module/agent sections, sequence of a save,
  data-flow note that PostgreSQL holds no profile), README (a section "Edit your CV": who can edit, the
  private-folder rule, manual edit, AI proposals and their cost, Save, history folder and restore,
  the two-page warning, the Linux permission note, where the version appears — the PDF file name —; the roadmap
  row for `cv-editing` and renumbered following rows; the "Use your own CV" section is linked from the
  read-only message). Verify: `git grep -n "profile is not editable\|not owned or editable" -- README.md docs openspec/specs` shows no stale
  statement; every link resolves; `openspec validate cv-editing --strict` is run by the owner (report that
  it is needed; do not run openspec CLI yourself).
- [x] 6.6 Full local verification as in CI: backend `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest -m "not integration"`
  (read the pyright summary: **0 errors**; state it explicitly in the commit message, with the pytest
  counts); on the test DB `uv run alembic upgrade head && uv run alembic check && uv run pytest -m integration`
  (no new migration is expected: `alembic check` must report no drift); frontend `npm ci && npm run lint && npm run typecheck && npm run build`;
  `docker compose up --build -d` smoke check (`http://localhost:3000/api/v1/health/ready` returns 200) and
  `npx playwright test`. Record the outputs in the commit message.
- [x] 6.7 Privacy check of the branch: `git diff main --name-only` contains no `.env`, nothing under
  `backend/profiles/private/`, no `*.private.*`, nothing under `backend/var/`; `git diff main -- backend/profiles`
  shows only the commented `retired_ids` example in `TEMPLATE.yaml`; the SHA-256 of the three committed
  profiles is unchanged; `git diff main | grep -E "sk-[A-Za-z0-9]{16,}"` finds nothing. Then **stop**: do not run
  section 7, do not push, archive or open a PR.

## 7. Owner tasks in Claude Code (not for the implementing agent)

- [ ] 7.1 Owner: manual test on the running stack with my private profile (under `backend/profiles/private/`;
  Claude Code never opens it): (a) edit by hand — change a summary, add a detail to a project (check the
  generated id), delete and re-add an item (new id, old one in `retired_ids`), reorder two experiences,
  preview, Save; (b) AI proposal with a real model (`AGENT_MODEL=openai-compatible:…`): rewrite one project
  description, check the why table and that no invented figure passes, accept, edit a word, Save, check
  1 credit debited and the refund on a forced failure (e.g. temporarily wrong model id); (c) the
  history folder has snapshots, my comments and key order in the YAML are intact (`git diff --no-index`
  between the snapshot and the file shows only my edits); (d) hand-edit the file in a text editor
  after loading the page and press Save → conflict message; (e) restore the first snapshot, then restore back;
  (f) the CV preview warns when I add enough text to overflow two pages; (g) Print / Save as PDF gives two
  A4 pages and the PDF file name carries the version; (h) screening and tailoring after an edit use the new
  profile. Report results to Claude Code without pasting profile text.
- [x] 7.2 Integration tests run by Claude Code: `uv run alembic upgrade head && uv run alembic check && uv run pytest -m integration`
  on the test database, plus `npx playwright test`; results reported.
- [x] 7.3 Final `/code-review` by Claude Code on the branch diff; fix the findings and re-run 6.6.
- [x] 7.4 (written without a real-model run: 7.1 not done, owner decision 2026-12-29) PR body (template in `docs/development-workflow.md`): Verification line with the real-model run
  (model id, native/prompted, one proposal accepted, one refund observed; no keys, no profile text),
  the pyright 0-error confirmation, and the note that the Docker mount for `profiles/private/` is now
  read-write.

## Workflow follow-up

Single CI run per change (see docs/development-workflow.md):

- Validate and archive locally (owner runs the openspec CLI): `openspec validate cv-editing --strict`, then
  `openspec archive cv-editing -y`; check that `openspec/specs/profile-editing/spec.md` and
  `openspec/specs/cv-edit-proposals/spec.md` got a Purpose line. Commit `docs(openspec): archive cv-editing`.
- Push once, open the PR with `gh pr create --body-file`, wait with `gh pr checks --watch`; if red, fix locally,
  re-run the failing check, push and wait again.
- Squash-merge with `gh pr merge --squash --delete-branch` after the owner's ok, then `git switch main && git pull`.
