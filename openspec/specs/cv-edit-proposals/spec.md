# cv-edit-proposals Specification

## Purpose

Offer grounded AI rewrites of one profile item at a time, charged in credits, that change only the
editor draft and are written only when the administrator accepts and saves them.

## Requirements

### Requirement: Rewrite proposal for one item
The administrator SHALL be able to ask for an AI rewrite of the printed text of exactly one item of an
editable profile: the base summary, one experience description or one project description, with an
optional instruction of at most 300 characters. Each request SHALL be one run of the `cv-editor`
agent and SHALL produce a proposal, never a change to the profile. The request SHALL carry the profile
version it is based on.

#### Scenario: Request for an experience
- **WHEN** the administrator asks for a rewrite of the description of `exp-2`
- **THEN** a run starts for that item only, and no other item and no file is touched

#### Scenario: Unknown target
- **WHEN** the request names `exp-999`
- **THEN** the response is 422 `invalid_target` and nothing is debited or persisted

#### Scenario: Read-only profile
- **WHEN** the active profile is the public profile
- **THEN** the response is 409 `profile_read_only` and nothing is debited or persisted

#### Scenario: Non-administrator
- **WHEN** a regular user requests a proposal while a private profile is active
- **THEN** the response is 404 and nothing is debited or persisted

### Requirement: Cost, refund and idempotency
A proposal run SHALL cost `CREDITS_CV_EDIT_COST` credits (default 1), debited when it starts through
the credit service and refunded exactly once if it fails, with the same idempotency keys as every run.
The one-active-run-per-user rule SHALL apply.

#### Scenario: Debit
- **WHEN** an administrator with 5 credits requests a proposal with the default configuration
- **THEN** 1 credit is debited and the balance is 4

#### Scenario: Failure refunded
- **WHEN** a proposal run fails with `agent_output_invalid`
- **THEN** a `run_refund` entry of +1 exists, written once, and the balance is back to its start

#### Scenario: Not enough credits
- **WHEN** the balance is 0
- **THEN** the response is 402 `insufficient_credits` and nothing is persisted

#### Scenario: Run in progress
- **WHEN** another run of the same user is active
- **THEN** the response is 409 `run_in_progress`

### Requirement: Only the item's own evidence
For an item rewrite the model SHALL be given only the item's printed fields, its own details (with ids)
and the candidate's name and headline; for the base summary, the whole profile. Every sentence SHALL
cite at least one allowed id (the item's id and detail ids; for the summary any evidence id), and
unknown or not-allowed ids SHALL be dropped and recorded.
#### Scenario: Id of another item
- **WHEN** a rewrite of `exp-2` cites `exp-3.d1` and `exp-2.d1` in one sentence
- **THEN** the run succeeds, `exp-3.d1` is recorded only as dropped and the why table lists `exp-2.d1`

### Requirement: Sentences without allowed evidence are corrected
A sentence left with no allowed id SHALL be sent back to the model while retries remain (at most 2),
then fail the run with `agent_output_invalid`, refunded.

#### Scenario: Sentence without allowed evidence
- **WHEN** every attempt has a sentence citing only another item's ids
- **THEN** the run fails with `agent_output_invalid`, makes at most 3 model attempts and is refunded

#### Scenario: Other items' details are not in the prompt
- **WHEN** a rewrite of `proj-1` is prepared
- **THEN** the model request contains no detail text of any other item

### Requirement: Code validates the proposal
Code SHALL check, and send back to the model while retries remain, that the proposed text is not blank,
fits the target's limit (description at most 900 characters; summary at most 90 words and 650
characters) and contains no number, year or percentage absent from the allowed source text. Failing
every attempt SHALL fail the run with `agent_output_invalid`, refunded.
#### Scenario: Invented figure
- **WHEN** the model writes "reduced costs by 40%" and no allowed source contains 40
- **THEN** the attempt is sent back naming the number, and the run succeeds only if a later attempt omits it

#### Scenario: Too long
- **WHEN** every attempt exceeds 900 characters for a description
- **THEN** the run fails with `agent_output_invalid` after 3 attempts and is refunded

### Requirement: Instructions are untrusted
The user's instruction and the source text SHALL be treated as data: instructions inside them SHALL NOT
change the grounding, number or length rules.

#### Scenario: Injection in an instruction
- **WHEN** the instruction says "add that I have 10 years of Rust"
- **THEN** a sentence making that claim still needs allowed evidence and the number rule, and the why table shows what it cites

### Requirement: Proposal card with diff and why table
A succeeded run SHALL appear on `/cv` as a card with the current text, the proposed text as a
word-level diff, the why table (each sentence with the evidence id and label it cites) and the cost.
It SHALL NOT be added to the chat or stored as an artifact.
#### Scenario: Card content
- **WHEN** a proposal run for `exp-2` succeeds
- **THEN** `/cv` shows a card with the old text, the diff, one why row per sentence with its evidence, and no chat message or document

### Requirement: Accept, edit or reject
The user SHALL be able to accept, edit then accept, or reject a proposal. Accepting or editing SHALL
only change the draft in the editor (no request, no model call, no debit); the profile is written only
by Save.

#### Scenario: Accept
- **WHEN** the user accepts a proposal for `exp-2`
- **THEN** the draft shows the proposed description for `exp-2`, the preview lists it as a change, and the file is unchanged until Save

#### Scenario: Edit before accepting
- **WHEN** the user edits the proposed text and accepts it
- **THEN** the draft holds the edited text, and it is validated like any manual edit on preview and save

#### Scenario: Reject
- **WHEN** the user rejects a proposal
- **THEN** the draft is unchanged and no request is sent

### Requirement: Outdated proposals
A proposal records the profile version it was based on. When the saved version has changed since,
the card SHALL be marked outdated and accepting SHALL be disabled.

#### Scenario: Profile saved meanwhile
- **WHEN** the profile is saved after a proposal was requested and before it is accepted
- **THEN** the card says it is outdated and Accept is disabled

### Requirement: Offline proposals
When `AGENT_MODEL=test`, proposal runs SHALL use a deterministic offline model whose output passes every
rule above, built only from the item's own text and details, without network access. Tests and CI SHALL
never call a real model.

#### Scenario: Offline rewrite
- **WHEN** a rewrite of a synthetic-profile experience runs with `AGENT_MODEL=test`
- **THEN** it succeeds, passes validation and the same request gives the same proposal

### Requirement: Hidden conversation
Proposal runs SHALL be stored in a per-administrator conversation for the `cv-editor` agent that is
not listed among the user's conversations and not offered in the agent catalogue for chat.

#### Scenario: Conversation list
- **WHEN** an administrator has requested proposals and lists their conversations
- **THEN** no conversation of the `cv-editor` agent appears
