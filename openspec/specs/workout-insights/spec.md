# workout-insights Specification

## Purpose

Shows the signed-in owner how their training is going, computed only from their own plans and logged
sets: load progression per exercise, personal records, training frequency and adherence to the plan.

## Requirements

### Requirement: Exercise identity
Exercises SHALL be grouped across plans by their normalized name: case-insensitive, with surrounding
spaces removed and inner spaces collapsed. The displayed name SHALL be the most recently used spelling.

#### Scenario: Same exercise in two plans
- **WHEN** plan A has "Bench Press" and plan C has "bench  press"
- **THEN** their logged sets appear in one bench press series

### Requirement: Max load over time
For each exercise with loaded sets, `/workouts` SHALL show the heaviest added load logged per session
over time. Sets without load SHALL NOT appear in this view.

#### Scenario: Progression
- **WHEN** bench press was logged at 60, 62.5 and 65 kg max in three sessions
- **THEN** the chart shows three points rising from 60 to 65 kg by session date

#### Scenario: Bodyweight only
- **WHEN** push-ups were never logged with load
- **THEN** no load chart is shown for push-ups

### Requirement: Personal records
`/workouts` SHALL show, per exercise, the heaviest load with its reps and date, and for `reps` exercises
logged with load the best estimated one-rep max (Epley: load x (1 + reps / 30)) using only sets of at
most 12 reps; for `time` exercises the longest time.

#### Scenario: Estimated 1RM
- **WHEN** the best set of squat is 5 reps at 100 kg
- **THEN** the estimated one-rep max shown is about 116.7 kg

#### Scenario: High reps excluded
- **WHEN** the only loaded set of curls has 15 reps
- **THEN** no estimated one-rep max is shown for curls

### Requirement: Sessions per week
`/workouts` SHALL show the number of completed sessions per ISO week for the last 12 weeks, including
weeks with zero sessions.

#### Scenario: Gap week
- **WHEN** there were 3 sessions two weeks ago and none last week
- **THEN** the chart shows 3 and 0 for those weeks

### Requirement: Adherence per session
Each completed session SHALL show planned versus done: logged sets out of planned sets, and how many
logged `reps` sets fell below the planned minimum reps or `time` sets below the planned seconds.

#### Scenario: Partial session
- **WHEN** a plan has 20 planned sets and the session logged 18, 3 of them under target
- **THEN** the session shows "18/20 sets, 3 below target"

### Requirement: Owner only
Insights SHALL be computed only from the signed-in user's plans and sessions and SHALL be available only
to them; the tracker link SHALL NOT give access to them.

#### Scenario: Two users
- **WHEN** users A and B both logged bench press
- **THEN** A's insights include only A's sets

### Requirement: Empty and accessible states
With no completed session the insights area SHALL explain how to start. Every chart SHALL have a text
alternative stating its latest values, and SHALL be readable from 360px wide screens.

#### Scenario: New user
- **WHEN** a user with plans but no sessions opens `/workouts`
- **THEN** a note explains that insights appear after the first session logged from a tracker link
