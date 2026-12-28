# workout-plans Specification

## Purpose

Turns a confirmed workout draft into an immutable, repeatable plan owned by the user, gives each plan
one revocable tracker link, and lists the user's plans and unsaved drafts.

## Requirements

### Requirement: Save a draft as a plan
`POST /api/v1/workouts` with a draft run id and the (possibly edited) plan SHALL create a plan owned by
the caller and return 201 with its id and tracker link. It SHALL cost nothing, call no model and create
no run.

#### Scenario: Save
- **WHEN** a user saves the draft of their succeeded draft run with every required value filled
- **THEN** the response is 201 with the plan id and a link `/w/<token>`, and the balance is unchanged

### Requirement: Source draft run checks
The draft run SHALL be a succeeded `draft` run of the `workout` agent owned by the caller. Another user's
run or an unknown run SHALL yield 404; a run that is not a succeeded workout draft SHALL yield 422
`invalid_source_run`.

#### Scenario: Foreign draft
- **WHEN** user B saves using user A's draft run id
- **THEN** the response is 404 and no plan is created

#### Scenario: Failed draft
- **WHEN** a user saves using a draft run that failed
- **THEN** the response is 422 `invalid_source_run`

### Requirement: Server-side validation of the saved plan
The submitted plan SHALL be validated with the draft limits and SHALL have no missing value. Its
exercises SHALL match the draft's in number and kind, in the same order; only names, notes and numeric
values may differ. Violations SHALL yield 422 naming each invalid field.

#### Scenario: Value still missing
- **WHEN** the submitted plan leaves pull-up reps empty
- **THEN** the response is 422 naming that field and no plan is created

#### Scenario: Extra exercise
- **WHEN** the submitted plan has one exercise more than the draft
- **THEN** the response is 422 and no plan is created

### Requirement: Idempotent save
At most one plan SHALL exist per draft run. Saving the same draft run again SHALL return 200 with the
existing plan and SHALL NOT apply the new values.

#### Scenario: Double click
- **WHEN** Save plan is sent twice for the same draft run
- **THEN** one plan exists and both responses carry the same id and link

### Requirement: Plans are immutable
A saved plan's title and exercises SHALL NOT change. Changing a plan means drafting and saving a new one.

#### Scenario: No edit endpoint
- **WHEN** a client sends PUT or PATCH to `/api/v1/workouts/<id>`
- **THEN** the response is 405 and the plan is unchanged

### Requirement: Tracker link
Each plan SHALL have exactly one tracker link built from a random token of at least 256 bits. The token
SHALL be shown to the owner whenever the plan is listed and SHALL NOT reveal the owner or the plan id.

#### Scenario: Link shown again
- **WHEN** the owner opens `/workouts` a week after saving
- **THEN** the plan's link is shown with a copy action

### Requirement: Regenerate the link
`POST /api/v1/workouts/<id>/token` SHALL replace the plan's token for its owner and return the new link;
the old link SHALL then answer 404. The plan's sessions SHALL be kept. Another user's plan SHALL yield 404.

#### Scenario: Revoke
- **WHEN** the owner regenerates the link of a plan
- **THEN** the old link answers 404, the new one opens the tracker, and past sessions are still listed

### Requirement: Saved state of a draft
The owner SHALL be able to find the plan saved from a draft run, so the draft card shows "Saved" with the
link instead of Save plan after a reload. Another user's draft run SHALL yield 404.

#### Scenario: Reload after saving
- **WHEN** the user reloads a workout conversation whose draft was saved
- **THEN** the card shows the plan as saved with its link and no Save plan action

### Requirement: Plans and drafts list
`/workouts` SHALL list, for the signed-in user only, their plans (title, exercise count, last session
date, link) and their workout conversations with a succeeded draft not yet saved, each opening the
conversation. It SHALL offer a "New plan" action.

#### Scenario: Unsaved draft
- **WHEN** a user drafted a plan, left without saving, and opens `/workouts`
- **THEN** the draft is listed under drafts and opens its conversation with the card ready to save

#### Scenario: Other user's plans
- **WHEN** user A opens `/workouts`
- **THEN** none of user B's plans or drafts appear

#### Scenario: Signed out
- **WHEN** an anonymous visitor opens `/workouts`
- **THEN** they are redirected to sign in
