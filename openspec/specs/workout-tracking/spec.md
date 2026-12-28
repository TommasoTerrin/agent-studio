# workout-tracking Specification

## Purpose

Lets whoever holds a plan's tracker link log a workout session from a phone without signing in: start
or resume a session, record each set actually done, and finish it, while seeing nothing beyond that
plan.

## Requirements

### Requirement: Link-scoped access
The tracker page `/w/<token>` and the API under `/api/v1/public/workouts/<token>` SHALL require no
sign-in and SHALL grant access to that one plan only. An unknown or regenerated token SHALL yield 404
with no hint whether it ever existed.

#### Scenario: Valid link, no session cookie
- **WHEN** a phone without a session opens a valid tracker link
- **THEN** the plan's tracker is shown

#### Scenario: Old link
- **WHEN** a link is opened after its token was regenerated
- **THEN** the response is 404, the same as for a token that never existed

### Requirement: What the tracker exposes
The tracker SHALL expose the plan's title and exercises, the session in progress if any, and for each
exercise the reps or seconds and load of its last logged set in the plan's most recent completed
session. It SHALL NOT expose the owner's name or email, other plans, past sessions, insights or ids of
other resources.

#### Scenario: Last time
- **WHEN** the last completed session logged bench press 8 reps at 60 kg as its last set
- **THEN** the tracker shows "last time: 8 x 60 kg" next to bench press

#### Scenario: Nothing else leaks
- **WHEN** the tracker API response is inspected
- **THEN** it contains no owner identity, no other plan and no list of past sessions

### Requirement: One session in progress per plan
Starting a session SHALL create a session in progress unless one exists, which SHALL be returned
instead. Opening the tracker with a session in progress SHALL resume it.

#### Scenario: Resume after reload
- **WHEN** the user reloads the tracker mid-session
- **THEN** the same session is shown with the sets already logged

#### Scenario: Start twice
- **WHEN** two start requests arrive for the same plan
- **THEN** exactly one session in progress exists

### Requirement: Logging sets in order
Each exercise's sets SHALL be logged in order: only the first set not yet logged can be logged. A logged
set SHALL record reps (for `reps`) or seconds (for `time`) and an optional added load, prefilled from the
plan and editable before logging. Values SHALL be within the draft limits, otherwise 422.

#### Scenario: Prefilled set
- **WHEN** the plan says bench press 4x8 at 60 kg and the user ticks set 1
- **THEN** set 1 is logged with 8 reps and 60 kg

#### Scenario: Fewer reps than planned
- **WHEN** the user changes set 3 to 6 reps before ticking it
- **THEN** set 3 is logged with 6 reps

#### Scenario: Out of order
- **WHEN** a request logs set 3 while set 2 is not logged
- **THEN** the response is 422 and nothing is logged

### Requirement: Undo the last set
The most recently logged set of an exercise in the session in progress SHALL be removable, so a mistaken
tick can be corrected; earlier sets SHALL NOT be removable.

#### Scenario: Wrong tick
- **WHEN** the user unticks set 2 right after ticking it, with no set 3 logged
- **THEN** set 2 is no longer logged and can be logged again

### Requirement: Extra sets
The user SHALL be able to log sets beyond the planned number, prefilled with the values of the last
logged set of that exercise.

#### Scenario: Fifth set
- **WHEN** 4 of 4 planned sets are logged and the user adds a set
- **THEN** set 5 is offered with the values of set 4 and can be logged

### Requirement: Finishing a session
Finishing SHALL mark the session completed with its end time. A session finished with no logged set
SHALL be discarded. A session in progress whose start is more than 24 hours old SHALL be closed the
same way (completed, or discarded if empty) the next time the tracker is opened.

#### Scenario: Finish
- **WHEN** the user finishes after logging 10 sets
- **THEN** the session is completed and the tracker offers to start a new one

#### Scenario: Empty session
- **WHEN** the user starts and finishes a session without logging anything
- **THEN** no session is stored

#### Scenario: Forgotten session
- **WHEN** the tracker is opened 30 hours after a session with logged sets was started and never finished
- **THEN** that session is completed and no session is in progress

### Requirement: Anonymous writes are protected
Writes through the tracker API SHALL pass the same-origin Origin check applied to all unsafe requests
and SHALL be accepted only for the token's own plan.

#### Scenario: Cross-site write
- **WHEN** a page on another origin posts a set to a valid tracker link
- **THEN** the response is 403 `csrf_failed` and nothing is logged

### Requirement: Mobile-first tracker page
The tracker page SHALL be usable one-handed on a 360px wide screen: one exercise per block with its
planned target, rest and "last time", large touch targets for ticking sets, labelled inputs and
keyboard-operable controls.

#### Scenario: Narrow screen
- **WHEN** the tracker is opened at 360px width
- **THEN** no horizontal scrolling is needed and every control is reachable and labelled
