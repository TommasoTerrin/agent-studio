# candidate-profile Specification

## Purpose

Provides the single source of truth about the candidate (experiences, skills, achievements and
evidence) that every generated statement must trace back to, and controls what of it is public.

## Requirements

### Requirement: Profile is configured, not per user
The system SHALL load exactly one candidate profile from the file at `CANDIDATE_PROFILE_PATH`.
The profile describes the deployment's candidate and is not owned or editable by application users.

#### Scenario: Custom profile path
- **WHEN** the backend starts with `CANDIDATE_PROFILE_PATH` pointing to a valid private profile
- **THEN** all generations use that profile

### Requirement: Profile validation
The profile SHALL be validated at startup. The backend SHALL refuse to start, naming the problem,
when the file is missing, is not valid YAML, violates the schema, contains duplicate ids, or when
a skill's evidence reference points to an id that does not exist.

#### Scenario: Dangling evidence reference
- **WHEN** a skill lists evidence id `exp-999` that no experience, project or achievement defines
- **THEN** startup fails with an error naming `exp-999`

#### Scenario: Duplicate id
- **WHEN** two achievements share the id `ach-1`
- **THEN** startup fails with an error naming the duplicated id

### Requirement: Evidence-addressable content
Every experience, project, achievement, education entry and certification SHALL have a unique,
stable id so that generated statements can reference them.

#### Scenario: Ids are resolvable
- **WHEN** the profile is loaded
- **THEN** every id resolves to exactly one profile item with its type and human-readable label

### Requirement: Synthetic example profile
The repository SHALL include a complete example profile that is explicitly marked synthetic (in its
metadata and its candidate name) and SHALL NOT contain real personal data. Private profiles matching
`profiles/*.private.yaml` SHALL be excluded from version control.

#### Scenario: Default configuration
- **WHEN** the application runs with the default `CANDIDATE_PROFILE_PATH`
- **THEN** the synthetic profile is used and its documents display that the candidate is fictional

### Requirement: Public profile endpoint
`GET /api/v1/profile/public` SHALL return only the candidate's display name, headline, location,
contact links and whether the profile is synthetic. It SHALL NOT expose experiences or evidence and
SHALL NOT require authentication.

#### Scenario: Public card
- **WHEN** an anonymous client calls `GET /api/v1/profile/public`
- **THEN** the response contains name, headline, location, links and `synthetic`, and no experience data
