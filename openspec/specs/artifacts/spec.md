# artifacts Specification

## Purpose

Stores generated documents durably and lets their owners preview them safely in the browser, download
them, and print them, without storing files in the database.

## Requirements

### Requirement: Artifact persistence
Each successful run SHALL produce at most one artifact whose file is stored on the artifact volume under a
server-generated key and whose metadata (id, owner, run, type, MIME type, size, SHA-256, created time) is
stored in the database. Files SHALL persist across container restarts.

#### Scenario: Restart
- **WHEN** the stack is restarted after a successful run
- **THEN** the artifact is still downloadable and its SHA-256 matches the metadata

### Requirement: Artifact metadata endpoint
`GET /api/v1/artifacts/{id}` SHALL return the owner's artifact metadata; other users' artifacts SHALL yield 404.

#### Scenario: Owner reads metadata
- **WHEN** the owner requests artifact metadata
- **THEN** the response includes id, run id, title, MIME type, size and created time

### Requirement: Safe inline preview
`GET /api/v1/artifacts/{id}/content` SHALL serve the owner's document as `text/html` inline with a Content
Security Policy that forbids scripts, plugins, forms, framing by other origins and external connections,
plus `X-Content-Type-Options: nosniff`.

#### Scenario: Preview headers
- **WHEN** the owner requests the content endpoint
- **THEN** the response is 200 `text/html` with a CSP containing `script-src 'none'` and `frame-ancestors 'self'`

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

### Requirement: Storage abstraction
Artifact file access SHALL go through a storage interface so that an object-storage implementation can be
added without changing run, conversation or API code. Storage keys SHALL never be derived from user input.

#### Scenario: Key safety
- **WHEN** a company name contains `../../etc`
- **THEN** the stored file path stays inside the artifact root
