# chat-workspace Specification

## Purpose

Defines the browser workspace where a signed-in user runs a job screening, follows its progress,
revisits past conversations (including read-only ones of retired agents) and works with generated
documents.

## Requirements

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

### Requirement: Brief composer
The composer SHALL collect one or more postings (text and optional label) up to the agent's maximum,
with actions to add and remove postings, plus optional context; it SHALL enforce the backend's length
and count limits client-side, show the cost for the current number of postings and the current
balance, and prefill the previous input of the conversation for follow-up runs.

#### Scenario: Follow-up run
- **WHEN** a user opens the composer in a conversation that already has a screening
- **THEN** the postings and context are prefilled with that input and can be edited before resubmitting

#### Scenario: Cost follows the postings
- **WHEN** the user adds a fourth posting with the default configuration
- **THEN** the composer shows a cost of 2 credits

#### Scenario: Maximum reached
- **WHEN** the composer holds the maximum number of postings
- **THEN** the add-posting action is disabled

### Requirement: Live run feedback
After submission the workspace SHALL show the brief as a user message and an assistant message that
displays the run status, the streamed text as it arrives and, on success, an artifact card or the
proposal card. The status line SHALL name the phase of the action that was started (screening,
tailoring or creating the CV). The composer and every run action SHALL be disabled while a run is
active.

#### Scenario: Streaming visible
- **WHEN** a run is executing
- **THEN** the assistant message text grows incrementally and a status indicator shows the current phase

#### Scenario: Tailoring phase
- **WHEN** a tailor run is executing
- **THEN** the status line says that a tailored summary is being drafted, and the Tailor CV and Create CV actions are disabled

### Requirement: Error and credit states
The workspace SHALL show clear, actionable messages for insufficient credits (with the balance), a run
already in progress, validation errors and run failures (stating that the credit was refunded, or that
no credit was charged for a run that cost nothing), and SHALL refresh the displayed balance after each
run.

#### Scenario: Out of credits
- **WHEN** a user with 0 credits submits a brief
- **THEN** the workspace shows an insufficient-credits message and the balance 0, and no assistant message is added

#### Scenario: Create CV fails
- **WHEN** a Create CV run fails
- **THEN** the workspace shows the failure stating that no credit was charged, and the balance is unchanged

### Requirement: Artifact preview, download and print
Selecting an artifact card SHALL open a preview panel that renders the document in a sandboxed frame,
with actions to download the HTML file and to print or save as PDF via the browser.

#### Scenario: Print document
- **WHEN** the user chooses Print in the preview panel
- **THEN** the browser print dialog opens for the document only, without the workspace UI

### Requirement: Responsive, accessible layout
The workspace SHALL be usable from 360px wide mobile screens to desktop, with keyboard-operable controls,
visible focus states and labelled form fields.

#### Scenario: Mobile layout
- **WHEN** the workspace is viewed at 375px width
- **THEN** the sidebar collapses behind a menu button and the composer and messages remain fully usable

### Requirement: Retired agent conversations
A conversation whose agent is no longer registered SHALL open read-only: its messages and artifact
cards are shown and documents can be previewed, downloaded and printed, no composer is offered, and a
note explains that the agent was retired and suggests starting a new screening.

#### Scenario: Old prospect conversation
- **WHEN** the user opens a conversation created with the Prospect Generator
- **THEN** its messages and document card are shown with the retired-agent note and no composer

### Requirement: Tailor CV actions
Below a successful screening the workspace SHALL list its postings in rank order, each with a "Tailor
CV" action showing the tailor cost and the balance. Choosing it SHALL start a tailor run for that
posting with a user message naming it; nothing SHALL be tailored without that choice.

#### Scenario: Choose a posting
- **WHEN** the user chooses "Tailor CV" on "Acme - AI Engineer"
- **THEN** a user message "Tailor CV for Acme - AI Engineer" appears and a tailor run starts for that posting only

#### Scenario: Not enough credits
- **WHEN** the user has 0 credits and the tailor cost is 1
- **THEN** choosing "Tailor CV" shows the insufficient-credits message and no run starts

### Requirement: Proposal card
A tailor result SHALL be shown as a card with the headline, the summary with its word count, the why
table (sentence, requirements addressed with their screening status, evidence ids with labels) and the
actions Accept, Edit and Create CV. Edit SHALL offer a summary text box with a live word and character
count and a headline choice limited to the approved options.

#### Scenario: Edit limits in the card
- **WHEN** the user's edited summary exceeds 90 words or 650 characters
- **THEN** the card shows the limit and Create CV is disabled

#### Scenario: Card after reload
- **WHEN** the user reloads a conversation with a tailor result
- **THEN** the proposal card is shown again with its why table and actions

### Requirement: Tailored CV card
Create CV SHALL add an assistant message with a document card for the tailored CV, which opens in the
preview panel with download and print.

#### Scenario: Print the tailored CV
- **WHEN** the user opens the tailored CV card and chooses Print
- **THEN** the browser print dialog opens for the two-page CV only
