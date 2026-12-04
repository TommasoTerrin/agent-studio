# web-session Specification

## Purpose

Defines the browser experience of signing up, signing in, seeing who is signed in and how
many credits remain, and signing out, with all authority delegated to the backend.

## Requirements

### Requirement: Sign-up and sign-in pages
The web app SHALL provide sign-up and sign-in pages that submit to the backend through the
same-origin `/api` proxy, show field-level validation errors and backend error messages, and
redirect to the app workspace on success.

#### Scenario: Successful sign-in
- **WHEN** a registered user submits correct credentials on the sign-in page
- **THEN** the user lands on the workspace showing their email and credit balance

#### Scenario: Failed sign-in
- **WHEN** a user submits a wrong password
- **THEN** the page shows a generic "invalid email or password" message and stays on sign-in

### Requirement: Protected workspace
Workspace pages SHALL require a valid session as determined by the backend (`GET /api/v1/auth/me`);
anonymous visitors SHALL be redirected to sign-in. The browser SHALL never store session tokens
in JavaScript-accessible storage.

#### Scenario: Anonymous visit
- **WHEN** a visitor without a session opens the workspace URL
- **THEN** they are redirected to the sign-in page

### Requirement: Identity and credit display
The workspace header SHALL show the signed-in user's email, their current credit balance, a
link to the public source repository and the candidate's public contact links, and SHALL refresh
the balance after each agent run completes or fails.

#### Scenario: Balance shown after sign-in
- **WHEN** a newly registered user reaches the workspace
- **THEN** the header shows 10 credits

### Requirement: Sign out
The workspace SHALL offer sign-out, which calls the backend logout and returns to the sign-in page.

#### Scenario: Sign out
- **WHEN** the user chooses sign out
- **THEN** the session cookie is cleared and visiting the workspace redirects to sign-in
