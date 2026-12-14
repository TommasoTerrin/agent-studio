# Spec Delta

## ADDED Requirements

### Requirement: Minimal profile data sent to the model
The profile content included in a model request SHALL contain the CV text and evidence (summary,
headline options, experience, education, languages, skill groups, projects, practices and details)
but SHALL NOT contain the phone number, email address or photo and badge file paths.

#### Scenario: Prompt without contact data
- **WHEN** a generation request is built from a profile with phone `+1 555 0100` and email `alex@example.com`
- **THEN** the text sent to the model contains neither value nor any image path, and still contains every evidence id
