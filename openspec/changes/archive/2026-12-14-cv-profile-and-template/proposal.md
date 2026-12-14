# Proposal: cv-profile-and-template

## Why

Agent Studio pivots from an HR-facing prospect report to a personal job-application kit whose only
user is the candidate (decision recorded in the new ADR 0006). Every later change of the new plan
(`job-screening`, `tailored-summary`, `company-context`) needs one structured, validated source of
truth that can (a) be rendered as the candidate's real two-page CV and (b) serve as addressable
evidence for the model. The current profile schema cannot produce a CV and has no stable ids for
hidden evidence, so this change comes first and involves no LLM.

## What Changes

- **Docs and decisions**: ADR `0006-personal-application-kit` (candidate-only user, EU AI Act
  rationale, credits as a spend cap, profile data sent to the model provider on each run, Prospect
  Generator kept until `job-screening`); a `docs/adr/README.md` index with status per ADR and the rule
  "read the index, open only relevant active ADRs" stated in CLAUDE.md; CLAUDE.md, README, workflow
  table and `openspec/config.yaml` context updated for the new purpose and change order.
- **BREAKING (profile file format)**: candidate profile **schema v2**, one model for the whole CV:
  identity and contacts, optional photo, default summary, approved headline options, typed experience
  (`job` / `research_collaboration`), education with optional badge, languages, skill groups, projects
  (`selected_ai` / `software_oss`), practices, and hidden per-item `details` with their own ids. v1
  files no longer load; `example.synthetic.yaml` and `TEMPLATE.yaml` are rewritten in v2.
- The profile code moves to a neutral package usable by both agents and non-AI code.
- The **Prospect Generator keeps working** against v2 (evidence index, prompt, offline test model,
  document) with contact details and image paths no longer sent to the model.
- **CV document**: a deterministic, self-contained A4 HTML CV rendered from the profile by a Jinja2
  template that replicates the layout of the reference CV PDF in `backend/profiles/private/`
  (header band with circular photo or initials, two visual columns, logical DOM order for ATS,
  embedded open-licensed fonts and icons, images as data URIs); optional `summary`/`headline`
  overrides for `tailored-summary`.
- **Access**: `GET /api/v1/cv` (authenticated, no credits, artifact CSP), a "CV" page in the web app
  with a sandboxed preview and "Print / Save as PDF", and CLI commands `validate-profile` and
  `render-cv`.
- Private profile files (`profiles/private/`, `*.private.*`) are ignored by git and Docker, enforced
  by a test.

Out of scope: any LLM call, screening, summary generation, web fetch, Canva API, CV translation, DOCX
export, server-side PDF, an API to edit the profile or the overrides.

Depends on: `prospect-agent`, `chat-and-artifacts` (artifact CSP and preview pattern).

## Capabilities

### New Capabilities
- `cv-document`: rendering the candidate profile as a printable two-page CV, and access to it
  (HTTP endpoint, web page with print, developer CLI).

### Modified Capabilities
- `candidate-profile`: schema v2 sections and validation rules (ids, dates, headline, summary limits,
  confined image paths), evidence-addressable content without achievements/certifications, private
  file exclusion, public endpoint never exposing phone or email.
- `prospect-document`: evidence labels now come from v2 items (experience, project, skill group,
  detail); the example scenario cites a detail id.
- `prospect-generation`: the profile content sent to the model excludes contact details and image
  paths.

## Impact

New packages `backend/app/profile/` (schema, loader, evidence index, CV renderer, templates, vendored
fonts/icons); `backend/app/agents/prospect/profile.py` removed and its importers updated
(`agents/prospect/*`, `agents/model_factory.py`, `api/v1/profile.py`, `main.py`); new router
`api/v1/cv.py`; artifact security headers shared from one module; `app/cli.py` gains two commands;
new dependency **Pillow** (image downscale); frontend `/cv` page, header link, `lib/backend.ts`
status helper; `.gitignore` / `backend/.dockerignore` rules; docs (`docs/adr/0006`, `docs/adr/README.md`,
CLAUDE.md, README, `docs/development-workflow.md`). No database migration; no new environment variable.
