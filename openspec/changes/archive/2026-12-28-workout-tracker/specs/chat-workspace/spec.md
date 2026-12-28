# Spec Delta

## MODIFIED Requirements

### Requirement: Conversation navigation
The workspace SHALL show a sidebar listing the user's conversations (title, relative time) with a "New
screening" action, and SHALL open a conversation at a stable URL that renders its persisted messages.
Workout conversations SHALL NOT appear in this sidebar; opening one at the workspace URL SHALL redirect
to its workout conversation page. This separation is interim: the `agent-hub` change replaces it with
the hub's per-agent workspaces, keeping existing conversation URLs working.

#### Scenario: Revisit history
- **WHEN** the user selects a previous conversation in the sidebar
- **THEN** its inputs, assistant messages and artifact cards are displayed

#### Scenario: Workout conversations kept apart
- **WHEN** a user with a screening and a workout conversation opens the workspace
- **THEN** the sidebar lists the screening conversation only

#### Scenario: Workout conversation opened at the workspace URL
- **WHEN** a user opens `/c/<id>` for one of their workout conversations
- **THEN** they are redirected to `/workouts/c/<id>`
