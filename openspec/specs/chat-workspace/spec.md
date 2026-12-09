# chat-workspace Specification

## Purpose

Defines the browser workspace where a signed-in user runs the Prospect Generator, follows its progress,
revisits past conversations and works with generated documents.

## Requirements

### Requirement: Conversation navigation
The workspace SHALL show a sidebar listing the user's conversations (title, relative time) with a "New
prospect" action, and SHALL open a conversation at a stable URL that renders its persisted messages.

#### Scenario: Revisit history
- **WHEN** the user selects a previous conversation in the sidebar
- **THEN** its briefs, assistant messages and artifact cards are displayed

### Requirement: Brief composer
The composer SHALL collect company name, company context, role title, job description and optional
instructions, enforce the backend's length limits client-side, show the run cost and current balance, and
prefill the previous brief of the conversation for follow-up runs.

#### Scenario: Follow-up run
- **WHEN** a user opens the composer in a conversation that already has a brief
- **THEN** the fields are prefilled with that brief and can be edited before resubmitting

### Requirement: Live run feedback
After submission the workspace SHALL show the brief as a user message and an assistant message that
displays the run status, the streamed text as it arrives and, on success, an artifact card. The composer
SHALL be disabled while a run is active.

#### Scenario: Streaming visible
- **WHEN** a run is executing
- **THEN** the assistant message text grows incrementally and a status indicator shows the current phase

### Requirement: Error and credit states
The workspace SHALL show clear, actionable messages for insufficient credits (with the balance), a run
already in progress, validation errors and run failures (stating that the credit was refunded), and SHALL
refresh the displayed balance after each run.

#### Scenario: Out of credits
- **WHEN** a user with 0 credits submits a brief
- **THEN** the workspace shows an insufficient-credits message and the balance 0, and no assistant message is added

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
