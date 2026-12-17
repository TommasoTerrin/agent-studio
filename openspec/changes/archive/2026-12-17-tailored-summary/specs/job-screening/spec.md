## ADDED Requirements

### Requirement: Screened postings are offered for tailoring
A successful screening SHALL store and stream, with its report, the list of its postings (input
position, display name, score, rank) and its run id, so the chat can offer a tailor action per
posting. Screenings stored before this requirement SHALL stay readable without tailor actions.

#### Scenario: Postings listed with the report
- **WHEN** a screening of 2 postings succeeds
- **THEN** the stream and the stored assistant message contain a `data-screening` part with the run id and both postings with their input position, name, score and rank

#### Scenario: Older screening
- **WHEN** the user opens a conversation whose screening was stored before tailoring existed
- **THEN** the report card is shown and no Tailor CV action is offered for it

### Requirement: Screening input stays compatible
A screening input SHALL be accepted with or without an explicit `kind: "screen"`, so inputs stored
before tailoring existed still validate and can be resubmitted.

#### Scenario: Stored input without kind
- **WHEN** a screening input stored without `kind` is submitted again
- **THEN** it is accepted as a screening with the same cost as before
