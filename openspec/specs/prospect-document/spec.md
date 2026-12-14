# prospect-document Specification

## Purpose

Renders a validated prospect report into a polished, self-contained HTML document that reads well
on screen and prints cleanly to PDF from the browser.

## Requirements

### Requirement: Deterministic rendering
The document SHALL be produced from the validated report and profile by a template, never by the
model emitting HTML. The same report and profile SHALL always render to identical HTML.

#### Scenario: Repeat rendering
- **WHEN** the same report is rendered twice
- **THEN** both outputs are byte-identical

### Requirement: Document content
The document SHALL contain, in order: header with candidate name, headline and target opportunity;
candidate summary; opportunity context; requirement matching with the cited evidence shown by its
profile label; relevant experiences; gaps and limitations; value proposition; professional
introduction; recommendation; footer with contact links and generation date. A synthetic profile SHALL
be labelled as fictional in the document. The root element SHALL be `<html lang="{language}">`, where
`{language}` is the short BCP 47 code (e.g. `it`, `en`) in the report's `language` field; if the value
is not a valid short code, the renderer SHALL fall back to `en`.

#### Scenario: Evidence labels
- **WHEN** a match cites the detail `exp-2.d1`
- **THEN** the document shows the human-readable text of that detail together with its parent experience, not only its id

#### Scenario: Document language
- **WHEN** a report with `language` = `it` is rendered
- **THEN** the root element is `<html lang="it">`

#### Scenario: Invalid language code
- **WHEN** a report's `language` is not a valid short BCP 47 code
- **THEN** the root element is `<html lang="en">`

### Requirement: Safe output
All report and profile text SHALL be HTML-escaped. The document SHALL contain no scripts, no external
requests and no inline event handlers; styles SHALL be embedded so the file is self-contained.

#### Scenario: Markup in a company name
- **WHEN** the company name is `<script>alert(1)</script>`
- **THEN** the document shows the literal text and contains no `<script>` element

### Requirement: Print-ready layout
The document SHALL include print styles for A4 with sensible margins, background printing where
supported, no splitting of individual match or experience blocks across pages where avoidable,
and hidden interactive elements when printed.

#### Scenario: Print preview
- **WHEN** the document is printed to PDF from a Chromium-based browser
- **THEN** pages are A4 with margins, colored section accents are preserved, and no match block is cut across a page boundary when it fits on one page
