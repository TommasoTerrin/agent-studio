# Proposal: cv-editing

## Why

The profile YAML is the single source of truth for the CV, for screening and for tailoring, but today
the only way to change it is a text editor, and nothing records what changed. The candidate wants to
fix, rewrite and extend the CV from the `/cv` page, with AI help on single items, without ever
leaving the rule "the CV is rendered from the YAML": no database copy of the profile, no parsing of
HTML or PDF, every edit approved, saved and versioned.

## What Changes

- **Editor on `/cv`** (the only place where the profile is edited; the per-posting tailored summary in
  the chat stays per run and is never saved to the profile): create, edit, delete and reorder items of
  every section — headline and `headline_options`, base summary, experience, projects, skill groups,
  education, languages, practices and hidden details — within the schema limits. Each edit is validated
  with the same `Profile` schema, shown as a before/after preview (rendered CV plus a list of changed
  fields) and written only on **Save**.
- **Who and what**: only an administrator, and only a profile under `backend/profiles/private/`. A
  synthetic or public profile, or any file outside `private/`, is never written: the editor is
  read-only and points to the README "Use your own CV" section.
- **Ids by code**: new items and details get generated ids (`proj-x.d11`), never typed by hand, never
  renumbered; a deleted id is recorded in `metadata.retired_ids` and never reused, so past screening
  reports never point at another item.
- **AI proposal per item**: rewrite of one item's printed text (experience or project description, or
  the base summary) using only that item's own details and the profile's facts. A card on `/cv` shows
  the diff and a why table; accept, edit or reject; nothing is written until Save. 1 credit
  (`CREDITS_CV_EDIT_COST`), refunded on failure, idempotent, through the existing run and credit
  machinery. Code validates length and evidence ids and that no number appears that the sources lack.
- **Versioned save**: validate, atomic write (temp file + rename) that preserves comments, key order and
  formatting, previous file kept in a gitignored history folder (retention `PROFILE_HISTORY_KEEP`),
  live reload of the profile, evidence index and CV assets without a restart. Restore = save an old
  snapshot as a new version. A save based on an outdated version is refused with 409, never overwrites.
- **Runs keep their profile**: a run in flight finishes with the profile it started with; new runs see
  the saved one.
- **YAML library**: PyYAML is replaced by `ruamel.yaml` for reading and writing (one parser, one set of
  YAML 1.2 semantics); `pyyaml` and `types-pyyaml` leave `pyproject.toml`; pyright strict stays at 0 errors.
- **CV**: a warning in the preview when the rendered CV overflows two A4 pages; the document `<title>`
  carries the profile version (default PDF file name) and nothing visible changes on the page.
- **Docker**: only `profiles/private/` is mounted writable; the rest of `profiles/` stays read-only.
- **Docs**: ADR 0009 "Profile editing and versioning"; CLAUDE.md (product description, change order
  `cv-editing` before `company-context`, branch `feat/cv-editing`), `docs/architecture.md`, README
  (editing, history, restore), `.env.example`, `docs/development-workflow.md`.

Out of scope: a third CV page or any template change; server-side PDF (print stays the browser's);
editing contacts, name, photo, labels, language or other `metadata` from the UI (edit the file);
uploading photos or badges; a profile copy in PostgreSQL; editing a synthetic or public profile;
multi-user or concurrent-editor merging beyond the conflict check; AI proposals for several items at
once, for skills or for education; persisting tailored summaries into the profile; parsing a CV from
HTML, PDF or Word; a real-model call in tests or CI.

Depends on: `model-providers`.
