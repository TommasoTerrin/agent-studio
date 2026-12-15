# screening-report Specification

## Purpose

Renders a grounded screening result into one self-contained, printable HTML report that ranks the
postings and shows, per requirement, the judgment and the profile evidence behind it.

## Requirements

### Requirement: Deterministic report rendering
The report SHALL be produced from the grounded result and the profile by a template, never by the
model emitting HTML. The same result, profile and date SHALL always render to identical HTML.

#### Scenario: Repeat rendering
- **WHEN** the same screening result is rendered twice with the same date
- **THEN** both outputs are byte-identical

### Requirement: Report content
The report SHALL contain, in order: a header with the candidate name, date and number of postings;
the user context if any; a ranking table (rank, posting name, score, must-haves met, missing
must-haves, keyword coverage); one section per posting in rank order; a method note; a footer with the
profile's public links. A synthetic profile SHALL be labelled fictional. The root element SHALL be
`<html lang="en">`.

#### Scenario: Ranking first
- **WHEN** three postings are screened
- **THEN** the ranking table lists all three in rank order before the first posting section

#### Scenario: Posting name fallback
- **WHEN** a posting has no label and the model found no role title
- **THEN** it is named `Posting N`, where N is its input position

### Requirement: Per-posting detail
Each posting section SHALL show its summary, score and breakdown, a prominent list of missing
must-haves when there are any, a requirement table (requirement, priority, status, evidence,
explanation) and the covered and missing keywords.

#### Scenario: Evidence labels
- **WHEN** a requirement cites the detail `exp-2.d1`
- **THEN** the report shows that detail's text together with its parent experience, not only its id

#### Scenario: Flagged claim
- **WHEN** a requirement lost all its evidence to unknown ids
- **THEN** its row shows status missing, an "unverified" flag and the dropped ids

### Requirement: Safe report
All posting, context, model and profile text SHALL be HTML-escaped. The report SHALL contain no
scripts, no inline event handlers and no external requests; styles are embedded. It SHALL be served
with the artifact Content Security Policy and previewed in a sandboxed frame.

#### Scenario: Markup in a posting
- **WHEN** a posting label is `<script>alert(1)</script>`
- **THEN** the report shows the literal text and contains no `<script>` element

### Requirement: Print-ready report
The report SHALL print on A4 with margins and backgrounds preserved, start each posting section on a
new page and avoid splitting a requirement row or the missing must-haves list across pages.

#### Scenario: Print preview
- **WHEN** a report of two postings is printed to PDF from a Chromium-based browser
- **THEN** each posting section starts on its own page and the accent colours are preserved
