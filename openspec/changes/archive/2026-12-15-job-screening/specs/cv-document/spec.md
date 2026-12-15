## MODIFIED Requirements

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
