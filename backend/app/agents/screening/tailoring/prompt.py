"""Tailor prompt construction: profile and context first, posting and R-numbered requirements
after it. Context, posting and requirement text are untrusted data: they are tag-delimited and
every `<` in them is written as `&lt;`, so they can never open or close a block."""

from collections.abc import Sequence

from app.agents.screening.prompt import neutralise, profile_block
from app.agents.screening.schemas import GroundedRequirement
from app.profile import EvidenceIndex, Profile


def requirement_line(number: int, requirement: GroundedRequirement, index: EvidenceIndex) -> str:
    """One R-line: `R{n} | priority | status | requirement | evidence: ids`.

    Evidence ids no longer in the current index are omitted; none left is written `none`."""
    ids = [evidence_id for evidence_id in requirement.evidence_ids if evidence_id in index]
    evidence = ", ".join(ids) if ids else "none"
    text = neutralise(requirement.requirement)
    return (
        f"R{number} | {requirement.priority} | {requirement.status} | {text} | evidence: {evidence}"
    )


def build_tailor_prompt(
    profile: Profile,
    context: str,
    posting_text: str,
    requirements: Sequence[GroundedRequirement],
) -> str:
    """Profile and context first (shared cache-friendly prefix), requirements numbered R1..Rn."""
    index = EvidenceIndex.from_profile(profile)
    lines = [
        requirement_line(number, requirement, index)
        for number, requirement in enumerate(requirements, start=1)
    ]
    requirements_block = "\n".join(lines)
    return "\n".join(
        [
            f"<candidate_profile>\n{profile_block(profile)}\n</candidate_profile>",
            f"<user_context>\n{neutralise(context)}\n</user_context>",
            f"<job_posting>\n{neutralise(posting_text)}\n</job_posting>",
            f"<screening_requirements>\n{requirements_block}\n</screening_requirements>",
        ]
    )
