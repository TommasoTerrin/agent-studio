# Design: cv-profile-and-template

## Context

See proposal.md for the why. Current state that shapes the approach (all verified in the code):

- The profile lives in `backend/app/agents/prospect/profile.py` (`CandidateProfile` v1: `candidate`,
  `skills[].evidence`, `experiences`, `projects`, `achievements`, `education`, `certifications`;
  `EvidenceIndex`; `load_profile`). It is imported by `agents/prospect/{prompt,render,runner,definition,
  cli,agent}.py`, `agents/model_factory.py`, `api/v1/profile.py` and `main.py` (loaded once at startup,
  fail fast, cached on `app.state.profile` / `app.state.evidence_index`).
- Evidence today: the test model (`make_test_report`) builds matches from `skill.evidence`; the
  grounding validator only checks that ids exist and that `relevant_experience_ids` are experiences.
  The prompt sends `profile.model_dump_json(exclude_none=True)`, i.e. the whole profile.
- Artifact preview (ADR 0005, `chat-and-artifacts`): `api/v1/artifacts.py` serves HTML with
  `default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:;
  connect-src 'none'; object-src 'none'; frame-ancestors 'self'; form-action 'none'; base-uri 'none'`.
  The frontend `ArtifactPanel` uses `<iframe sandbox="allow-same-origin allow-modals">` and
  `contentWindow.print()`; this was verified in Chromium and manually by the owner, with an "open in a
  new tab" fallback link. The Next.js proxy forwards response headers (CSP included) unchanged.
- Container: the Dockerfile copies `app/` and `profiles/` (with `profiles/*.private.yaml` and
  `profiles/private` excluded by `backend/.dockerignore`), and Compose mounts `./backend/profiles` at
  `/app/profiles:ro`, so private profiles and their images are read from the mount at runtime, never
  baked into the image. `.gitignore` ignores `backend/profiles/*.private.yaml` and
  `backend/profiles/private/`, `backend/var/` and `/backend/*.html`.
- `app/cli.py` calls `get_settings()` before dispatching; `Settings` requires `POSTGRES_PASSWORD` and
  `JWT_SECRET_KEY`, so a profile-only command must dispatch before building `Settings`.
- Registration (`POST /auth/register`) is open; `AdminUser` / `require_admin` exist in `api/deps.py`;
  the frontend session exposes `role`.
- Pillow is not a dependency. `email-validator` is.

ADRs 0001 (modular monolith), 0003 (storage), 0005 (topology, preview) apply unchanged; ADR 0006 is
added by this change.

## Goals / Non-Goals

**Goals:** one validated profile model serving both the CV and the evidence index; a CV that looks
like the reference CV PDF in `backend/profiles/private/`, prints to two A4 pages and parses well;
no regression of the Prospect Generator.

**Non-Goals:** editing the profile in the app, per-user profiles, override API, PDF generation on the
server, localisation beyond the `lang` attribute, date words and heading overrides.

## Decisions

### 1. Package placement: neutral `app/profile/`

```
backend/app/profile/
  __init__.py        # re-exports Profile, load_profile, ProfileError, EvidenceIndex, EvidenceItem
  schema.py          # Pydantic v2 models (schema version 2) and cross-field validation
  loader.py          # load_profile(path) -> Profile: YAML, schema, image-path confinement
  evidence.py        # EvidenceItem, EvidenceIndex (id -> kind, label, text, parent_id)
  images.py          # image file -> downscaled data URI (Pillow)
  cv/
    __init__.py      # render_cv, CvAssets, prepare_cv_assets
    render.py
    templates/cv.html.j2, templates/icons.html.j2, templates/cv.css
    assets/fonts/*.woff2 + OFL-Lato.txt, OFL-OpenSans.txt
```

The profile is consumed by agents (prompt, evidence, test model), by the API (`/profile/public`,
`/cv`) and by the CLI; later `tailored-summary` (an agent) mounts its summary on the CV. Because
`agents/` must never import `modules/`, the profile and the CV renderer cannot live in `modules/`.
`app/profile/` may import only the standard library, Pydantic, PyYAML, Jinja2, Pillow and `app.core`;
it must not import `app.agents`, `app.modules`, `app.api`, `app.db` or `app.models`. A new unit test
`tests/test_import_boundaries.py` enforces both rules by parsing imports with `ast`.

Alternatives: keep it in `agents/prospect/` (non-AI code would import an agent package, and the CV
endpoint would depend on the agent that `job-screening` will delete); `modules/profile/` (agents could
not use it). Rejected.

`app/agents/prospect/profile.py` is removed; there is no compatibility shim.

### 2. Profile schema v2

YAML shape (values here are illustrative and fictional):

```yaml
metadata: {synthetic: true, version: 2}
language: en                        # short BCP 47 code -> <html lang>
identity:
  name: Alex Example (synthetic)
  headline: Backend & AI Engineer · Python Services     # must be in headline_options
  photo: null                       # relative to this file's directory, e.g. photo.png
  contacts:
    phone: "+1 555 0100"
    email: alex@example.com
    linkedin: {label: "LinkedIn: Alex Example", url: "https://www.linkedin.com/in/example-alex"}
    github: https://github.com/example-alex
    location: Remote (Europe)
summary: ...                        # <= 90 words and <= 650 characters
headline_options: [Backend & AI Engineer · Python Services, Platform Engineer · APIs & Data]
experience:
  - id: exp-3
    kind: job                       # job | research_collaboration
    org: Fabrikam Labs (fictional)
    role: AI Engineer
    start: "2022-11"                # YYYY-MM
    end: null                       # null = present
    description: ...
    details:                        # hidden, evidence only
      - {id: exp-3.d1, text: ...}
education:
  - {institution: ..., degree: ..., date: "2016-07", badge: null}
languages: [{name: English, level: C1}]
skill_groups:
  - {id: skill-backend, label: Backend, items: [Python, FastAPI, PostgreSQL], note: null, details: []}
projects:
  - {id: proj-1, group: selected_ai, name: ..., description: ..., url: null, details: [...]}   # selected_ai | software_oss
practices: {title: Engineering workflow, items: [...]}
labels: {}                          # optional heading / "present" overrides, see decision 6
```

Validation (all in the model, except image files in the loader):
- `extra="forbid"` everywhere, so a v1 file fails naming `candidate`, `achievements`, ...;
  `metadata.version` must be `2`.
- Item ids match `^[a-z0-9]+(-[a-z0-9]+)*$` (max 50). Detail ids must be `<parent id>.<suffix>` with
  suffix `^[a-z0-9-]+$` and the parent being the item that contains the detail. All ids (items and
  details) are unique across the profile. Ids are explicit, never derived from list position, so
  reordering details never changes their ids.
- Dates are `YYYY-MM` strings (regex); `start <= end` compares the strings. Education `date` uses the
  same type.
- `identity.headline in headline_options`; `headline_options` 1-10 unique entries.
- Summary: `len(summary.split()) <= 90` and `len(summary) <= 650` — one helper
  `check_summary(text)` reused for the override.
- Links: LinkedIn and GitHub URLs `https` (or `http`) only; email via `EmailStr`; phone
  `^[+0-9 ().-]{5,30}$`. The rendered `tel:` href is built from `+` and digits only.
- Bounded sizes (keep the prompt and the page bounded): experience ≤ 12, projects ≤ 16,
  skill_groups ≤ 10 (items ≤ 20, each ≤ 60 chars), education ≤ 6, languages ≤ 8, details ≤ 10 per
  item (each ≤ 500 chars), descriptions ≤ 900 chars, practices items ≤ 8.
- `Profile.public_links()` returns `[LinkedIn, GitHub]` as `{label, url}` for the public card and the
  prospect document footer.

Skill groups carry no evidence references (the brief does not ask for them); the old "dangling
evidence reference" check becomes a check that each detail's parent prefix names an existing item.

### 3. Image paths and embedding (Pillow)

Loader: `photo` and `badge` must be relative, contain no `..` component, resolve (after
`Path.resolve()`) inside the profile file's directory, exist, be ≤ 10 MB and have a `.png`, `.jpg`,
`.jpeg` or `.webp` suffix; errors name the field (`identity.photo`, `education.0.badge`).

`images.py`: `image_data_uri(path, max_short_side) -> str` opens with Pillow, checks the decoded
format is PNG/JPEG/WEBP (Pillow's default `MAX_IMAGE_PIXELS` guards decompression bombs; any Pillow
error becomes `ProfileError`), applies `ImageOps.exif_transpose`, keeps the alpha channel (`RGBA` when
the source has transparency, else `RGB`), downscales only (`thumbnail`) so the shorter side is at most
800 px for the photo (≈ 68 mm frame at 300 dpi) and 240 px for badges, and encodes **WebP**
(quality 85, `method=6`), returning `data:image/webp;base64,...`. A ~1.4 MB transparent PNG cut-out
becomes roughly 50-120 KB. Output is deterministic for a given Pillow version.

`prepare_cv_assets(profile, profile_dir) -> CvAssets` runs once at startup (after `load_profile`) and
is cached on `app.state.cv_assets`; the CLI calls it directly. The profile is immutable at runtime,
so per-request work is template rendering only.

Why Pillow: the reference photo is a large transparent PNG; embedding it raw would make every CV
response ~2 MB of base64. Pillow is the standard, typed, wheel-only imaging library; nothing else in
the stack can resize PNG/WebP with alpha. Alternative "user pre-resizes the photo, enforce ≤ 300 KB":
rejected as error-prone for the user; the 10 MB cap stays as a guard.

### 4. CV HTML under the existing CSP

The CV reuses the artifact CSP unchanged. The constant and the security headers move from
`api/v1/artifacts.py` to `app/api/document_headers.py` (`DOCUMENT_SECURITY_HEADERS`), used by both
routers.

- **Fonts** (user decision: Lato for name/headings, Open Sans for body): `font-src data:` only allows
  data URIs, so "self-hosted" means woff2 files vendored under `app/profile/cv/assets/fonts/` and
  inlined as base64 `@font-face` at import time (a URL route would need a CSP change and would break
  the downloaded or new-tab copy). Files, Latin subset (covers Italian accents): `lato-latin-400-normal`,
  `lato-latin-700-normal`, `open-sans-latin-400-normal`, `open-sans-latin-700-normal` from the
  Fontsource npm packages (`@fontsource/lato@5`, `@fontsource/open-sans@5`, fetched from
  `https://cdn.jsdelivr.net/npm/<pkg>@5/files/<file>.woff2`), with each package's SIL OFL 1.1 text.
  About 130 KB of base64 per CV. Fallback stack: `"Lato", "Helvetica Neue", Arial, sans-serif` and
  `"Open Sans", Arial, sans-serif`.
- **Icons**: Tabler Icons (MIT), outline set: `phone`, `mail`, `brand-linkedin`, `brand-github`,
  `map-pin` (Tabler still ships brand icons). Inlined as SVG macros in `icons.html.j2` with
  `aria-hidden="true" focusable="false"`, `stroke="currentColor"`. Licenses for fonts and icons are
  recorded in a new `backend/THIRD_PARTY_NOTICES.md` (same style as `frontend/THIRD_PARTY_NOTICES.md`).
- **Images**: data URIs (decision 3), allowed by `img-src data:`.
- Jinja2 `Environment(autoescape=select_autoescape(["html", "j2"]), undefined=StrictUndefined)` as in
  the prospect renderer; CSS inlined in `<style>`. No `<script>`, no event handlers, no `<link>`.

### 5. Layout: two fixed A4 sheets, grid areas decouple DOM order from visual columns

- `@page { size: A4; margin: 0 }`; each page is a `<section class="sheet">` of `210mm × min 297mm`
  with its own padding; sheet 1 has `break-after: page`. `print-color-adjust: exact` (+ `-webkit-`)
  keeps the header band, quote marks and photo fill. Screen: sheets centred on a warm grey background
  with a soft shadow, removed in `@media print`.
- **Sheet 1 header** (full-bleed band `#F5F2EE`, bottom rule 2px `#C08A62`, ~88 mm high): circular frame
  ~68 mm on the left — background `#D9C3B0` behind the photo, `object-fit: cover;
  object-position: 50% 0` (works for transparent cut-outs), thin `#C08A62` ring; without a photo the
  frame shows initials (first letters of the first two words of the name, ignoring a parenthesised
  part, Lato 700, `#5C4433`, `aria-hidden="true"`). Right: name Lato 700 ~30pt `#5C4433`; headline
  ~11pt uppercase with `letter-spacing: .08em` (CSS `text-transform`, the DOM keeps the profile text);
  a 1.5px `#C08A62` rule; contact rows with icons — phone and email side by side on one row, then
  LinkedIn, GitHub, location.
- **Sheet 1 body**: CSS grid, two columns (`1fr 1fr`, gap ~12 mm), with
  `grid-template-areas: "summary edu" "summary lang" "skills exp" "aiproj rnd"`. The DOM order is
  summary, experience, R&D, selected AI projects, skills, education, languages; `grid-area` places them
  visually. Rows are shared by both columns, so a tall cell leaves white space in the other column —
  the reference layout already pairs rows this way. Summary: Open Sans in a box with large pale-tan
  (`#D9C3B0`) quotation marks drawn with `::before`/`::after` (`content: "\201C"` / `"\201D"`, Lato
  700 ~64pt, absolutely positioned) — pseudo-content is not part of the extracted text.
- **Sheet 2** (rendered only when there are `software_oss` projects or practices): grid
  `"software practices"`.
- Typography: section headings Lato 700, uppercase, ~14pt, `#4A3B33`; body Open Sans ~10pt, `#3A3330`;
  item titles bold; experience title "Org | Role · Mon YYYY – Present"; experience descriptions
  `text-align: justify`; `hyphens: manual` everywhere; `break-inside: avoid` on every item;
  `orphans/widows: 3`.
- Links: `<a href>` for email (`mailto:`), phone (`tel:`), LinkedIn, GitHub and project URLs, with
  `target="_blank" rel="noopener noreferrer"`; colour inherits (no blue underline) so the print looks
  like the reference, links stay clickable in the PDF.
- Synthetic profile: a small note "Fictional example profile" in the header band.

Alternative considered: one flowing document relying on grid/column fragmentation across pages.
Rejected: Firefox fragments grids poorly and page-2 placement would depend on content height. The
cost of fixed sheets is that page-2 sections come last in the DOM (after languages) instead of next to
the selected AI projects; parsers still see clear headings. If sheet-1 content is too tall it flows
over the sheet height (visible in the print check, never clipped).

### 6. Language, dates and headings

`language` drives `<html lang>` (same short-code regex and `en` fallback as the prospect renderer).
Dates render as `Mon YYYY` from a built-in month table for `en` and `it` (other languages fall back to
`en`). Headings default to English (`Technical skills`, `Selected AI projects`, `Education`,
`Languages`, `Professional experience & R&D`, `AI R&D collaboration`, `Software projects & open
source`) plus `Present`; the optional `labels` mapping (fixed keys, `extra="forbid"`) overrides any of
them. Practices use `practices.title`. No translation logic.

### 7. Render API and overrides

`render_cv(profile, assets, *, summary: str | None = None, headline: str | None = None) -> str`.
A headline override must be in `headline_options`; a summary override must pass `check_summary`;
otherwise `ValueError` naming the field. No HTTP API for overrides in this change.

### 8. Prospect Generator on v2

- `EvidenceIndex.from_profile` emits kinds `experience` (label "Role at Org", text description),
  `project` (name, description), `skill_group` (label, "items; note") and `detail` (label
  "<parent label>: <detail text>", text, `parent_id`). Education, languages and practices are not
  evidence ids (they stay readable in the prompt). `relevant_experience_ids` remains experience-only.
- `prompt.profile_block` dumps the profile excluding `identity.contacts.phone`,
  `identity.contacts.email`, `identity.photo` and `education[*].badge` (see spec
  `prospect-generation`). `instructions.md` is updated to describe v2 ids (experience, project, skill
  group, detail) and drops achievements/certifications.
- `make_test_report`: for each skill-group item mentioned in the job description (same word-boundary
  matching), evidence = the group id plus up to two experience/project/detail ids whose text mentions
  the item; `strong` when ≥ 2 ids, else `partial`. Corpus uses `profile.summary` and all items.
  Existing limits (12 matches, clipped explanations) unchanged.
- `render_report` maps kinds to display labels (`Experience`, `Project`, `Skills`, `Detail`), uses
  `identity` for name/headline/location, `summary`, `public_links()` for the footer, and shows each
  relevant experience's description (v2 has no `highlights`).
- `api/v1/profile.py` builds the card from `identity` and `public_links()`; phone and email are never
  returned.

### 9. Synthetic profile and tests

The new `example.synthetic.yaml` keeps the fictional person and employers of the current file and
keeps short ids (`exp-1`..`exp-4`, `proj-1`.., `skill-*`, details `exp-1.d1`) so existing tests need
only targeted id changes (`ach-*` → detail ids). It must fill two pages: 4 experiences (3 `job`, 1
`research_collaboration`), 2 education entries, 2 languages, 5 skill groups, 2 `selected_ai` and 3
`software_oss` projects, 3 practices, 2-3 details per experience/project, no photo, no badge. It keeps
the deliberate gaps (no Rust, no Kubernetes operations, no people management). Phone `+1 555 0100`
(reserved fictional range), email at `example.com`.

### 10. Access

- **Endpoint** `api/v1/cv.py`: `GET /api/v1/cv`, `CurrentUser`; if the profile is not synthetic and
  `user.role != "admin"` → `NotFoundError` (404, no profile data); else
  `render_cv(app.state.profile, app.state.cv_assets)` with `DOCUMENT_SECURITY_HEADERS` and
  `text/html; charset=utf-8`. No credits, no DB writes. Admin-only for a real profile because
  registration is open and the CV carries phone, email and photo; the deployment owner is the admin
  (`app.cli create-admin`). Integration tests (they need users) in `tests/integration/test_cv_api.py`.
- **Frontend**: `frontend/src/app/(app)/cv/page.tsx` (server component) probes the CV with a new
  `backendStatus(path)` helper in `lib/backend.ts` (GET with the forwarded cookie, body discarded,
  returns the status) and renders either the not-available message or the client component
  `components/cv/cv-preview.tsx`: a toolbar with "Print / Save as PDF" and "Open in new tab", and an
  `<iframe src="/api/v1/cv" sandbox="allow-same-origin allow-modals allow-popups
  allow-popups-to-escape-sandbox">`. Print reuses the verified `contentWindow.focus(); print()`
  pattern; the new-tab link (`/api/v1/cv`, same origin through the proxy, cookie sent) is the fallback
  and is always visible. `allow-popups*` lets CV links open in a new tab from the preview; with no
  `allow-scripts` and `script-src 'none'` nothing can open a popup without a user click. The site
  header gets a "CV" link for signed-in users. Styling follows the app identity (warm paper, ink,
  deep-teal accent).
  Alternative: a dedicated print route — unnecessary, since print from the same-origin sandboxed frame
  is already verified.
- **CLI**: `app/cli.py` gains `validate-profile [path]` and `render-cv [--profile PATH] --out PATH`.
  These two subcommands are dispatched before `get_settings()`; only when `path`/`--profile` is omitted
  do they read `Settings().candidate_profile_path`. `render-cv` creates the parent directory; the
  documented default is `var/cv/cv.html` (`backend/var/` is already git- and docker-ignored). Neither
  prints profile text (only "ok: <path>" or the `ProfileError` message, which names fields, not
  values — consistent with the existing loader).

### 11. Ignore rules

Add `backend/profiles/*.private.*` to `.gitignore` and `profiles/*.private.*` to
`backend/.dockerignore` (keeping the existing `private/` rules). `tests/test_private_files_ignored.py`
runs `git check-ignore -q` for `backend/profiles/private/photo.png`, `backend/profiles/private/x.yaml`,
`backend/profiles/me.private.yaml` and `backend/profiles/me.private.png` (skip if `git` is missing;
`# noqa: S603, S607` with a justification comment), and asserts the `.dockerignore` lines exist.

## Risks / Trade-offs

- [Real profile overflows two pages] → schema size limits, synthetic profile sized to fill two
  pages, owner print checks (tasks 13.1-13.2); headings and spacing are CSS
  variables to tighten.
- [Grid rows leave white space when one column is much taller] → mirrors the reference; acceptable.
- [Visual order differs from DOM order] → intended for parsers; the CV has only links as focusable
  elements, so keyboard order impact is minimal.
- [Fonts add ~130 KB per response] → Latin subset, four files only; `Cache-Control: no-store` is kept
  because the CV contains personal data.
- [Pillow adds a native dependency] → wheels exist for the Python 3.13 slim image; only operator files
  are decoded; size cap and decompression-bomb guard.
- [Breaking profile format] → only the synthetic and template files are committed; the user's real
  profile is written in v2 from the start (task 13.2).
- [Firefox print from the frame unverified] → always-visible "Open in new tab" link.

## Migration Plan

No database or environment change. Deploy = rebuild images. A deployment pointing
`CANDIDATE_PROFILE_PATH` at a v1 file fails at startup with errors naming the v1 fields; rewrite it in
v2 following `profiles/TEMPLATE.yaml`. Rollback = previous image plus the v1 file.

## Open Questions

- Admin-only CV for a real profile (decision 10) is the default; the user may prefer "any signed-in
  user". Changing it later only touches the router check and one scenario.
- Whether the user wants Italian headings/date words on the CV: supported through `labels` and
  `language: it` without code changes.
