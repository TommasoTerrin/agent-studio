## REMOVED Requirements

### Requirement: Brief input
**Reason**: The Prospect Generator is removed (ADR 0007); its brief is replaced by the screening request.
**Migration**: Use the `job-screening` capability, requirement "Screening request".

### Requirement: Structured report
**Reason**: The prospect report is replaced by the per-posting requirement analysis.
**Migration**: See `job-screening`, requirement "Per-posting requirement analysis".

### Requirement: Qualitative recommendation
**Reason**: Screening ranks postings with a score computed by code from the model's per-requirement judgments.
**Migration**: See `job-screening`, requirements "Score computed by code" and "Ranking".

### Requirement: Grounding in the profile
**Reason**: Replaced by code validation of evidence ids with retry, drop and flag.
**Migration**: See `job-screening`, requirement "Evidence ids are validated by code".

### Requirement: Gaps are reported
**Reason**: Unsupported requirements are now judged `missing` per requirement.
**Migration**: See `job-screening`, requirement "Per-posting requirement analysis".

### Requirement: Untrusted brief content
**Reason**: The brief no longer exists; the same protection applies to postings and context.
**Migration**: See `job-screening`, requirement "Untrusted postings and context".

### Requirement: Execution limits and metadata
**Reason**: Limits now apply to a multi-posting screening.
**Migration**: See `job-screening`, requirement "Execution limits and failures".

### Requirement: Offline test model
**Reason**: The offline model now produces screening analyses.
**Migration**: See `job-screening`, requirement "Offline test model".

### Requirement: Minimal profile data sent to the model
**Reason**: Moved unchanged to the screening agent.
**Migration**: See `job-screening`, requirement "Minimal profile data sent to the model".
