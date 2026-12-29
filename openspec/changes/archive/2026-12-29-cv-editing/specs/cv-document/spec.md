## ADDED Requirements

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
