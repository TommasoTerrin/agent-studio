# Spec Delta

## MODIFIED Requirements

### Requirement: Document content
The document SHALL contain, in order: header with candidate name, headline and target opportunity;
candidate summary; opportunity context; requirement matching with the cited evidence shown by its
profile label; relevant experiences; gaps and limitations; value proposition; professional
introduction; recommendation; footer with contact links and generation date. A synthetic profile SHALL
be labelled as fictional in the document. The root element SHALL be `<html lang="{language}">`, where
`{language}` is the short BCP 47 code (e.g. `it`, `en`) in the report's `language` field; if the value
is not a valid short code, the renderer SHALL fall back to `en`.

#### Scenario: Evidence labels
- **WHEN** a match cites the detail `exp-2.d1`
- **THEN** the document shows the human-readable text of that detail together with its parent experience, not only its id

#### Scenario: Document language
- **WHEN** a report with `language` = `it` is rendered
- **THEN** the root element is `<html lang="it">`

#### Scenario: Invalid language code
- **WHEN** a report's `language` is not a valid short BCP 47 code
- **THEN** the root element is `<html lang="en">`
