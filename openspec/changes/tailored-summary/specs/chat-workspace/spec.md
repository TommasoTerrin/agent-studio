## MODIFIED Requirements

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

## ADDED Requirements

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
preview panel with download and print. When the summary was edited by hand the card SHALL say that the
summary was edited by hand and not checked against the profile.

#### Scenario: Print the tailored CV
- **WHEN** the user opens the tailored CV card and chooses Print
- **THEN** the browser print dialog opens for the two-page CV only

#### Scenario: Edited CV card
- **WHEN** the CV was created from an edited summary
- **THEN** its card shows the edited-by-hand note
