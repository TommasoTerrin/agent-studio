## MODIFIED Requirements

### Requirement: Identity and credit display
The workspace header SHALL show the signed-in user's email as a link to the account page, their
current credit balance, a link to the public source repository and the candidate's public contact
links, and SHALL refresh the balance after each agent run completes or fails and after a top-up.

#### Scenario: Balance shown after sign-in
- **WHEN** a newly registered user reaches the workspace
- **THEN** the header shows 10 credits and the email links to the account page

## ADDED Requirements

### Requirement: Account page
Signed-in users SHALL have an account page showing their balance, their recent credit history and a
button that adds the maximum self-service top-up. A double click or a retry after a network error
SHALL add the credits at most once.

#### Scenario: Top-up from the account page
- **WHEN** a user with 0 credits selects "Add 10 credits" with the default configuration
- **THEN** the page and the header show 10 credits and the history lists one top-up entry

#### Scenario: Double click
- **WHEN** the user clicks the top-up button twice quickly
- **THEN** only one top-up entry is created

#### Scenario: Anonymous visit
- **WHEN** a visitor without a session opens the account page
- **THEN** they are redirected to sign-in
