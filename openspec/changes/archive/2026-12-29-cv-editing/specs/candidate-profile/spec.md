## MODIFIED Requirements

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

## ADDED Requirements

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
