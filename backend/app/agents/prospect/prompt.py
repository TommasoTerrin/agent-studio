"""User prompt construction. Brief text is untrusted data, so it is tag-delimited and every `<`
in it is written as `&lt;`: it can never open or close a block. Nothing else is escaped, so
`R&D` or `C++ & Rust` reach the model (and come back in its output) as written."""

import re

from app.agents.prospect.profile import CandidateProfile
from app.agents.prospect.schemas import ProspectBrief

_BRIEF_FIELDS = (
    "company_name",
    "company_context",
    "role_title",
    "job_description",
    "additional_instructions",
)


def profile_block(profile: CandidateProfile) -> str:
    """Compact, stable JSON so instructions + profile form a cache-friendly prefix."""
    return profile.model_dump_json(exclude_none=True)


def build_user_prompt(brief: ProspectBrief, profile: CandidateProfile) -> str:
    parts = [
        f"<candidate_profile>\n{profile_block(profile)}\n</candidate_profile>",
        "<opportunity>",
    ]
    for name in _BRIEF_FIELDS:
        value: str = getattr(brief, name)
        parts.append(f"<{name}>\n{_neutralise(value)}\n</{name}>")
    parts.append("</opportunity>")
    return "\n".join(parts)


def _neutralise(value: str) -> str:
    return value.replace("<", "&lt;")


def extract_field(prompt: str, name: str) -> str:
    """Inverse of `build_user_prompt` for one opportunity field (used by the offline model)."""
    match = re.search(rf"<{name}>\n(.*?)\n</{name}>", prompt, re.DOTALL)
    return match.group(1).replace("&lt;", "<") if match else ""


def extract_profile_json(prompt: str) -> str:
    match = re.search(r"<candidate_profile>\n(.*?)\n</candidate_profile>", prompt, re.DOTALL)
    return match.group(1) if match else "{}"
