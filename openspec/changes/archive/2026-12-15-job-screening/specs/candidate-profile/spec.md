## MODIFIED Requirements

### Requirement: Synthetic example profile
The repository SHALL include a complete example profile that is explicitly marked synthetic (in its
metadata and its candidate name) and SHALL NOT contain real personal data; it is the profile used by
the automated tests and the code default when `CANDIDATE_PROFILE_PATH` is unset. Private profiles
matching `profiles/*.private.*` or stored under `profiles/private/` SHALL be excluded from version
control.

#### Scenario: Default configuration
- **WHEN** the backend is built with settings that do not set `CANDIDATE_PROFILE_PATH` (as in the tests)
- **THEN** the synthetic profile is used and its documents display that the candidate is fictional

## ADDED Requirements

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
