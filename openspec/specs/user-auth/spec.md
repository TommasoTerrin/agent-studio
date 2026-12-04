# user-auth Specification

## Purpose

Lets people create an account, start and end an authenticated browser session, and ensures
each user can only access their own resources, with an admin role for operator actions.

## Requirements

### Requirement: Registration
The system SHALL let a visitor register with an email and a password of 10 to 128 characters.
Emails SHALL be normalised to lowercase and be unique case-insensitively. A successful
registration SHALL create the user with role `user`, start a session and return the user.

#### Scenario: Successful registration
- **WHEN** a visitor posts a new email and a valid password to `POST /api/v1/auth/register`
- **THEN** the response is 201 with the user's id, email and role, and a session cookie is set

#### Scenario: Duplicate email
- **WHEN** a visitor registers with an email that already exists in any letter case
- **THEN** the response is 409 with code `email_taken` and no user is created

#### Scenario: Weak password
- **WHEN** a visitor registers with a 9-character password
- **THEN** the response is 422 and no user is created

### Requirement: Password storage
Passwords SHALL be stored only as Argon2id hashes and SHALL never be returned by the API or written to logs or traces.

#### Scenario: Stored credential
- **WHEN** a user registers
- **THEN** the database row contains an Argon2id hash and not the plaintext password

### Requirement: Login
The system SHALL authenticate an active user by email and password and start a session.
Failed attempts SHALL return the same error regardless of whether the email exists.

#### Scenario: Valid credentials
- **WHEN** a user posts correct credentials to `POST /api/v1/auth/login`
- **THEN** the response is 200 with the user and a session cookie is set

#### Scenario: Wrong password or unknown email
- **WHEN** a client posts a wrong password, or an email that is not registered
- **THEN** the response is 401 with code `invalid_credentials` in both cases

#### Scenario: Deactivated account
- **WHEN** a deactivated user posts correct credentials
- **THEN** the response is 401 with code `invalid_credentials`

### Requirement: Session cookie
A session SHALL be a signed token with an expiry (default 480 minutes) carried in a cookie
that is `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` when `AUTH_COOKIE_SECURE` is true.
The token SHALL never be returned in a response body.

#### Scenario: Expired session
- **WHEN** a request carries a session token past its expiry
- **THEN** protected endpoints respond 401 with code `not_authenticated`

#### Scenario: Tampered token
- **WHEN** a request carries a session token with an invalid signature
- **THEN** protected endpoints respond 401 with code `not_authenticated`

### Requirement: Logout
`POST /api/v1/auth/logout` SHALL clear the session cookie and respond 204, whether or not a valid session exists.

#### Scenario: Sign out
- **WHEN** an authenticated user calls logout
- **THEN** the response is 204 and the response expires the session cookie

### Requirement: Current user
`GET /api/v1/auth/me` SHALL return the authenticated user's id, email, role and current credit balance, and 401 when unauthenticated.

#### Scenario: Authenticated
- **WHEN** a signed-in user calls `GET /api/v1/auth/me`
- **THEN** the response is 200 with id, email, role and `credits`

#### Scenario: Anonymous
- **WHEN** a request without a session calls `GET /api/v1/auth/me`
- **THEN** the response is 401

### Requirement: CSRF protection
State-changing requests (POST, PUT, PATCH, DELETE) to `/api/v1/` SHALL be rejected with 403
and code `csrf_failed` unless the `Origin` header (or, when absent, the `Referer` origin)
equals the configured `APP_BASE_URL` origin.

#### Scenario: Cross-site form post
- **WHEN** a POST arrives with `Origin: https://evil.example`
- **THEN** the response is 403 with code `csrf_failed` and nothing is changed

#### Scenario: Missing origin information
- **WHEN** a POST arrives with neither `Origin` nor `Referer`
- **THEN** the response is 403 with code `csrf_failed`

### Requirement: Resource ownership
Endpoints that read or modify user-owned resources SHALL only operate on resources owned by
the authenticated user. A resource owned by another user SHALL be reported as not found (404),
indistinguishable from a non-existent one.

#### Scenario: Accessing another user's resource
- **WHEN** user A requests a resource id that belongs to user B
- **THEN** the response is 404 and no data about the resource is returned

### Requirement: Admin role and bootstrap
Users SHALL have role `user` or `admin`. Admin endpoints SHALL return 403 with code `forbidden`
to non-admin users. Admin rights SHALL be assignable only by an operator command run on the
server (`create-admin`/`promote` CLI), never through the public API.

#### Scenario: Non-admin calls admin endpoint
- **WHEN** a user with role `user` calls an `/api/v1/admin/` endpoint
- **THEN** the response is 403 with code `forbidden`

#### Scenario: Operator promotes a user
- **WHEN** the operator runs the promote command with an existing email
- **THEN** that user's role becomes `admin`
