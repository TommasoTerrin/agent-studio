## MODIFIED Requirements

### Requirement: Download
`GET /api/v1/artifacts/{id}/download` SHALL return the same bytes with `Content-Disposition: attachment` and a
safe filename derived from a hint provided by the agent (ASCII letters, digits and hyphens, no path
separators, at most 80 characters before `.html`). Documents stored before this change keep their
original filename.

#### Scenario: Download filename
- **WHEN** the owner downloads the report of a screening of 3 postings generated on 2026-12-14
- **THEN** the filename is `screening-3-postings-2026-12-14.html` and the body equals the stored file

#### Scenario: Unsafe hint
- **WHEN** an agent's filename hint is `../../etc/passwd`
- **THEN** the filename is `etc-passwd.html`

#### Scenario: Older document
- **WHEN** the owner downloads a prospect document generated before the Prospect Generator was retired
- **THEN** it is returned with its stored filename, e.g. `prospect-ai-engineer-acme-labs.html`
