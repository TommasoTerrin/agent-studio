# Proposal: prospect-agent

## Why

The product's value is the Prospect Generator: a grounded, well-structured explanation of why
the candidate fits an opportunity, and where they do not. It must be reliable before it is
wired into chat, and it must be impossible for it to cite experience that is not in the
candidate profile.

## What Changes

- A validated **candidate profile** (YAML) with stable ids for experiences, projects,
  achievements, education and certifications; a committed, clearly synthetic example profile;
  configuration to point at a private real profile; a public endpoint exposing only the
  candidate's name, headline and contact links.
- An **agent registry** and a small agent contract so the platform can list and execute agents
  without knowing their internals; `GET /api/v1/agents`.
- A **model factory** turning `AGENT_MODEL` / `AGENT_EFFORT` into a Pydantic AI model; `test`
  selects a deterministic offline model.
- The **Prospect Generator** Pydantic AI agent: validated brief input, `NativeOutput` structured
  report, instructions that treat job/company text as untrusted data, and a grounding validator
  that rejects unknown evidence ids and triggers model retries.
- Deterministic **HTML rendering** of the report with Jinja2 (autoescape) and print-ready CSS.
- A developer CLI to run one real generation from a brief file and write the HTML locally
  (manual verification with a real model before the chat exists).

Out of scope: HTTP run endpoints, persistence of runs/artifacts, streaming, evals (later changes).

Depends on: `foundation`, `identity-and-credits` (only for authenticating `GET /api/v1/agents`;
the agent itself does not depend on users or credits).

## Capabilities

### New Capabilities
- `candidate-profile`: loading, validating and publicly exposing the configured candidate profile.
- `agent-catalog`: discovering registered agents and their cost.
- `prospect-generation`: turning a brief and the profile into a validated, grounded report.
- `prospect-document`: rendering a report into a printable HTML document.

### Modified Capabilities
(none)

## Impact

New `backend/app/agents/` package, `backend/profiles/example.synthetic.yaml`, deps
`pydantic-ai-slim[anthropic,logfire]`, `pyyaml`; new endpoints `GET /api/v1/agents` and
`GET /api/v1/profile/public`.
