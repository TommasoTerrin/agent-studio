# candidate-profile Specification

## Purpose

Provides the single source of truth about the candidate (experiences, skills, achievements and
evidence) that every generated statement must trace back to, and controls what of it is public.

## Requirements

### Requirement: Profile is configured, not per user
The system SHALL load exactly one candidate profile from the file at `CANDIDATE_PROFILE_PATH`.
The profile describes the deployment's candidate and is not owned by application users. Only an
administrator MAY change it, only through the CV page, only when the file lies under
`backend/profiles/private/` and is neither synthetic nor public (capability `profile-editing`); a
committed profile is never written by the application.

#### Scenario: Custom profile path
- **WHEN** the backend starts with `CANDIDATE_PROFILE_PATH` pointing to a valid private profile
- **THEN** all generations use that profile

#### Scenario: Committed profile is never written
- **WHEN** the public or the synthetic profile is active and any editing request is made
- **THEN** the file is byte-identical afterwards

### Requirement: Profile validation
The profile SHALL be validated at startup. The backend SHALL refuse to start, naming the problem,
when the file is missing, is not valid YAML, violates the schema, contains duplicate ids, has a detail
id not prefixed by its parent id, has an experience whose start is after its end, has a headline that
is not one of its headline options, or has a summary longer than 90 words or 650 characters.

#### Scenario: Dangling evidence reference
- **WHEN** a detail has the id `exp-999.d1` and no item `exp-999` exists
- **THEN** startup fails with an error naming `exp-999.d1`

#### Scenario: Duplicate id
- **WHEN** two projects share the id `proj-1`
- **THEN** startup fails with an error naming the duplicated id

#### Scenario: Detail id without parent prefix
- **WHEN** experience `exp-1` has a detail with id `proj-2.d1`
- **THEN** startup fails with an error naming `proj-2.d1`

#### Scenario: Start after end
- **WHEN** an experience has start `2024-05` and end `2023-01`
- **THEN** startup fails with an error naming that experience id

#### Scenario: Headline not approved
- **WHEN** the headline is not one of `headline_options`
- **THEN** startup fails with an error naming `headline`

#### Scenario: Summary too long
- **WHEN** the summary has 91 words
- **THEN** startup fails with an error naming `summary`

### Requirement: Evidence-addressable content
Every experience, project and skill group, and every hidden detail, SHALL have a unique, stable id so
that generated statements can reference them. Detail ids SHALL be `<parent id>.<suffix>`.

#### Scenario: Ids are resolvable
- **WHEN** the profile is loaded
- **THEN** every id resolves to exactly one profile item with its type and human-readable label

#### Scenario: Detail resolves with its parent
- **WHEN** `proj-1.d2` is resolved
- **THEN** its type is detail, its parent is `proj-1` and its label includes the detail text

### Requirement: Synthetic example profile
The repository SHALL include a complete example profile that is explicitly marked synthetic (in its
metadata and its candidate name) and SHALL NOT contain real personal data; it is the profile used by
the automated tests and the code default when `CANDIDATE_PROFILE_PATH` is unset. Private profiles
matching `profiles/*.private.*` or stored under `profiles/private/` SHALL be excluded from version
control.

#### Scenario: Default configuration
- **WHEN** the backend is built with settings that do not set `CANDIDATE_PROFILE_PATH` (as in the tests)
- **THEN** the synthetic profile is used and its documents display that the candidate is fictional

### Requirement: Public profile endpoint
`GET /api/v1/profile/public` SHALL return only the candidate's display name, headline, location,
contact links (LinkedIn and GitHub) and whether the profile is synthetic. It SHALL NOT expose phone,
email, photo, experiences or evidence and SHALL NOT require authentication.

#### Scenario: Public card
- **WHEN** an anonymous client calls `GET /api/v1/profile/public`
- **THEN** the response contains name, headline, location, links and `synthetic`, and no experience data

#### Scenario: No direct contact data
- **WHEN** an anonymous client calls `GET /api/v1/profile/public`
- **THEN** the response contains neither the profile's phone number nor its email address

### Requirement: Profile describes the whole CV
The profile (schema version 2) SHALL hold everything the CV shows: identity (name, headline, optional
photo), contacts (phone, email, LinkedIn label and URL, GitHub URL, location), language, default
summary, headline options, experience, education, languages, skill groups, projects and practices,
plus hidden per-item details used only as evidence. A version 1 profile SHALL be rejected.

#### Scenario: Version 1 profile
- **WHEN** the backend starts with a profile that has a `candidate` section and `achievements`
- **THEN** startup fails with an error naming the unexpected fields

#### Scenario: Complete profile loads
- **WHEN** the synthetic example profile is loaded
- **THEN** it has at least one item in every section and validation succeeds

### Requirement: Profile images are confined
Photo and badge paths SHALL be relative paths that resolve to an existing PNG, JPEG or WebP file
inside the directory of the profile file. Absolute paths, paths containing `..`, missing files,
other formats and files larger than 10 MB SHALL fail validation.

#### Scenario: Path traversal
- **WHEN** the photo path is `../../etc/passwd`
- **THEN** validation fails with an error naming the photo field

#### Scenario: Missing image
- **WHEN** the badge path names a file that does not exist
- **THEN** validation fails with an error naming the badge field

### Requirement: Private profile files stay private
Files under `backend/profiles/private/` and files matching `backend/profiles/*.private.*` SHALL be
excluded from version control and from the backend image build context; the running backend SHALL
read them from the mounted profiles directory.

#### Scenario: Ignored by git
- **WHEN** `git check-ignore` is asked about `backend/profiles/private/photo.png` and `backend/profiles/me.private.yaml`
- **THEN** both paths are reported as ignored

#### Scenario: Ignored by the image build
- **WHEN** the backend image is built
- **THEN** `.dockerignore` excludes `profiles/private` and `profiles/*.private.*`

### Requirement: Public profile copy
A profile MAY be marked `metadata.public: true`. A public profile SHALL NOT contain a phone number,
email address or location, and SHALL NOT also be marked synthetic; otherwise loading fails naming the
field. Every private context document SHALL have a committed `*.public.*` twin with personal contact
data redacted.

#### Scenario: Public profile with an email
- **WHEN** a profile marked public contains `identity.contacts.email`
- **THEN** validation fails with an error naming the email field

#### Scenario: Public and synthetic
- **WHEN** a profile is marked both public and synthetic
- **THEN** validation fails with an error naming `metadata`

### Requirement: Public profile is the documented default
`.env.example` SHALL point `CANDIDATE_PROFILE_PATH` at the committed public profile
`profiles/tommaso-terrin.public.yaml`, which SHALL load and be marked public. Anyone running a fork
replaces it with their own profile.

#### Scenario: Example configuration
- **WHEN** the value of `CANDIDATE_PROFILE_PATH` in `.env.example` is loaded
- **THEN** the profile is valid and marked public

### Requirement: Committed profile files
The only files under `backend/profiles/` tracked by git SHALL be `TEMPLATE.yaml`,
`example.synthetic.yaml` and files matching `*.public.*`; every tracked `*.public.yaml` SHALL load as a
public profile. The backend image SHALL contain these files and never a private profile or image.

#### Scenario: Image contents
- **WHEN** the backend image is built and its `/app/profiles` directory is listed
- **THEN** it contains the template, the synthetic profile and the public profile with its image, and nothing from `private/` or matching `*.private.*`

### Requirement: Retired ids
`metadata` SHALL accept an optional `retired_ids` list (default empty, at most 1000 entries) of ids
that were deleted and must not be assigned again. Loading SHALL fail naming the id when a live id also
appears in `retired_ids`. The schema version stays 2 and profiles without the field remain valid.

#### Scenario: Live id also retired
- **WHEN** `proj-a` exists and `metadata.retired_ids` contains `proj-a`
- **THEN** loading fails with an error naming `proj-a`

#### Scenario: Older profile
- **WHEN** a version 2 profile without `retired_ids` is loaded
- **THEN** it validates and `retired_ids` is empty

### Requirement: One YAML parser with YAML 1.2 semantics
Profile files SHALL be read and written with `ruamel.yaml` only; the application SHALL NOT depend on
PyYAML. Reading SHALL follow YAML 1.2: for example the bare words `yes`, `no`, `on` and `off` are
strings. The committed profiles SHALL load to the same values as before the change, and loading then
dumping an unedited committed profile SHALL reproduce its bytes.

#### Scenario: Committed profiles unchanged
- **WHEN** `TEMPLATE.yaml`, the synthetic profile and the public profile are loaded
- **THEN** each validates, and dumping it again without edits gives the identical text

#### Scenario: YAML 1.2 boolean words
- **WHEN** a skill item is written as the bare word `no`
- **THEN** it loads as the string `no`

#### Scenario: Syntax error position only
- **WHEN** a profile contains invalid YAML
- **THEN** startup fails with an error giving line, column and problem, and none of the file's text
