# cv-document Specification

## Purpose

Renders the configured candidate profile as the candidate's own printable two-page CV, without any
model call, and makes it available in the web app, over HTTP and from the command line.

## Requirements

### Requirement: Deterministic CV rendering
The CV SHALL be produced from the validated profile by a template, never by a model. Rendering the
same profile with the same overrides SHALL always produce byte-identical HTML.

#### Scenario: Repeat rendering
- **WHEN** the same profile is rendered twice without overrides
- **THEN** both outputs are byte-identical

### Requirement: CV content
The CV SHALL show: name, headline, contact rows (phone, email, LinkedIn, GitHub, location; absent
contacts omitted), summary, technical skills (group label with items and optional note), selected AI
projects, education (institution, degree, date, optional badge), languages, professional experience
(`job`), R&D collaborations (`research_collaboration`), software and open-source projects, and practices.
Hidden `details` SHALL NOT appear.

#### Scenario: All sections present
- **WHEN** the synthetic profile is rendered
- **THEN** every listed section heading and every experience, project, skill group, education entry and language of the profile appears in the output

#### Scenario: Details stay hidden
- **WHEN** a project has a detail with text "internal evidence only"
- **THEN** that text does not appear in the CV

#### Scenario: Empty section omitted
- **WHEN** the profile has no `research_collaboration` experience
- **THEN** the CV has no R&D collaboration heading

### Requirement: Logical reading order
The document order SHALL be: header and contacts, summary, professional experience, R&D
collaboration, selected AI projects, technical skills, education, languages, then (page two)
software and open-source projects and practices, regardless of the two-column visual placement.
Text SHALL be real text (no text in images) and hyphenation SHALL be disabled.

#### Scenario: DOM order for parsers
- **WHEN** the text content of the rendered CV is extracted in document order
- **THEN** the summary precedes the first experience, experiences precede projects, projects precede skills, and skills precede education and languages

### Requirement: Document language
The root element SHALL be `<html lang="{language}">` with the profile's `language` (a short BCP 47
code, default `en`). Dates SHALL render as abbreviated month and year (`Mar 2023`) and an open-ended
period SHALL end with the "present" label; headings SHALL use English defaults unless the profile
overrides them.

#### Scenario: Italian profile
- **WHEN** a profile with `language: it` is rendered
- **THEN** the root element is `<html lang="it">`

#### Scenario: Ongoing experience
- **WHEN** an experience has start `2023-03` and no end
- **THEN** its period reads `Mar 2023 – Present` with the default labels

### Requirement: Photo or initials
When the profile has a photo, the CV SHALL embed it inside the circular header frame as a data URI,
downscaled and keeping transparency. Without a photo, the frame SHALL show the candidate's initials.
Education badges SHALL be embedded the same way.

#### Scenario: Photo present
- **WHEN** the profile references a PNG photo next to the profile file
- **THEN** the CV contains exactly one `<img>` in the header whose `src` starts with `data:image/` and no file path

#### Scenario: Photo absent
- **WHEN** the profile has no photo and the name is `Alex Example`
- **THEN** the header frame shows `AE` and the CV contains no `<img>` for the photo

### Requirement: Self-contained and safe CV
All profile text SHALL be HTML-escaped. The CV SHALL contain no scripts, no inline event handlers and
no external requests: styles, fonts and icons are embedded. The only URLs SHALL be the profile's own
links (`https`, `http`, `mailto`, `tel`) as anchors and `data:` URIs.

#### Scenario: Markup in a project name
- **WHEN** a project name is `<script>alert(1)</script>`
- **THEN** the CV shows the literal text and contains no `<script>` element

#### Scenario: No external resources
- **WHEN** the synthetic profile is rendered
- **THEN** every `src` and `url(...)` in the output is a `data:` URI and every `href` is one of the profile's links

### Requirement: Print-ready A4 layout
The CV SHALL print on A4 with backgrounds preserved, at most two pages for a profile within the
schema's limits as exercised by the synthetic profile, no experience, project, skill group or
education entry split across pages, and clickable links in the saved PDF.

#### Scenario: Print to PDF
- **WHEN** the synthetic CV is printed to PDF from Chrome or Firefox with default settings
- **THEN** the PDF has at most two A4 pages, the header band and quote marks are visible, and the LinkedIn link is clickable

### Requirement: Synthetic CV is labelled
A CV rendered from a profile marked synthetic SHALL state visibly that the person is fictional.

#### Scenario: Synthetic label
- **WHEN** the synthetic profile is rendered
- **THEN** the CV contains a visible note that the profile is fictional

### Requirement: Summary and headline overrides
Rendering SHALL accept an optional summary and headline that replace the profile's defaults. A
headline override SHALL be one of the profile's headline options and a summary override SHALL meet
the profile summary limits (at most 90 words and 650 characters); otherwise rendering SHALL fail.

#### Scenario: Overrides applied
- **WHEN** the CV is rendered with a valid summary override and the second headline option
- **THEN** the output contains the override texts and not the default summary or headline

#### Scenario: Unapproved headline
- **WHEN** the CV is rendered with a headline that is not in the headline options
- **THEN** rendering fails with an error naming the headline field

### Requirement: CV endpoint
`GET /api/v1/cv` SHALL return the rendered CV of the configured profile as `text/html` inline with the
artifact Content Security Policy, `X-Content-Type-Options: nosniff` and `Cache-Control: private,
no-store`, without debiting credits. It SHALL require authentication (401 otherwise).

#### Scenario: Admin reads the CV
- **WHEN** an authenticated administrator requests `GET /api/v1/cv`
- **THEN** the response is 200 `text/html` with a CSP containing `script-src 'none'` and `frame-ancestors 'self'`, and the balance is unchanged

#### Scenario: Anonymous request
- **WHEN** a client without a session requests `GET /api/v1/cv`
- **THEN** the response is 401

### Requirement: CV visibility for non-administrators
Because registration is open, a CV of a private profile (neither synthetic nor public) SHALL be served
only to administrators; other authenticated users SHALL receive 404. The CV of a synthetic or public
profile SHALL be served to any authenticated user.

#### Scenario: Regular user and real profile
- **WHEN** a non-admin user requests `GET /api/v1/cv` while a profile that is neither synthetic nor public is configured
- **THEN** the response is 404 and contains no profile data

#### Scenario: Regular user and synthetic profile
- **WHEN** a non-admin user requests `GET /api/v1/cv` while the synthetic profile is configured
- **THEN** the response is 200 with the CV

#### Scenario: Regular user and public profile
- **WHEN** a non-admin user requests `GET /api/v1/cv` while a public profile is configured
- **THEN** the response is 200 with the CV, which contains no phone number or email address

### Requirement: CV page in the web app
Signed-in users SHALL reach a "CV" page from the site header. It SHALL show the CV in a sandboxed
frame without script permission and offer "Print / Save as PDF", which prints only the CV, with a
fallback link that opens the CV in a new tab. When the CV is unavailable the page SHALL say so.

#### Scenario: Print from the page
- **WHEN** the user selects "Print / Save as PDF" on the CV page
- **THEN** the browser print dialog opens for the CV document only

#### Scenario: CV not available
- **WHEN** the backend answers 404 for the CV
- **THEN** the page shows a message that no CV is available instead of an empty frame

### Requirement: CV command line
The backend SHALL provide `validate-profile [path]`, which reports the profile valid or names each
problem and exits non-zero, and `render-cv --out <path>`, which writes the CV HTML. Neither command
SHALL need database or authentication settings when a profile path is given.

#### Scenario: Invalid profile
- **WHEN** `validate-profile` runs on a profile whose headline is not in its headline options
- **THEN** it prints an error naming `headline` and exits with a non-zero status

#### Scenario: Render to a file
- **WHEN** `render-cv --profile profiles/example.synthetic.yaml --out var/cv/cv.html` runs
- **THEN** the file contains the same HTML as the endpoint would return for that profile

### Requirement: Version marker in the document title
Rendering SHALL accept an optional profile version. When given, the document `<title>` SHALL read
`<name> – CV · <version>` (the default file name when the browser saves a PDF); no visible text,
layout or element of the page SHALL change. Rendering with the same profile, overrides and version
SHALL remain byte-identical, and without a version the title SHALL be `<name> – CV`.

#### Scenario: Title carries the version
- **WHEN** the CV endpoint is requested for a profile whose version is `3f9a1c07d2ab`
- **THEN** the title is `Alex Example – CV · 3f9a1c07d2ab` and the body text is the same as without a version

#### Scenario: No version
- **WHEN** the CV is rendered without a version
- **THEN** the title is `Alex Example – CV`

#### Scenario: Version changes after a save
- **WHEN** the profile is saved with a different summary and the CV is requested again
- **THEN** the title carries a different version

### Requirement: Draft preview endpoint
`POST /api/v1/cv/preview` SHALL render a validated draft of the editable profile content as the CV,
following the visibility and editability rules of `profile-editing`, without writing a file, debiting
credits or changing the running profile.

#### Scenario: Preview of a draft
- **WHEN** an administrator posts a draft with another summary for an editable profile
- **THEN** the rendered HTML contains that summary and `GET /api/v1/cv` still returns the saved summary
