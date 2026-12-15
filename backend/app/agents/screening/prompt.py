"""User prompt construction, one call per posting. Context and posting are untrusted data: they
are tag-delimited and every `<` in them is written as `&lt;`, so they can never open or close a
block. Nothing else is escaped, so `R&D` or `C++ & Rust` reach the model as written."""

import re

from app.profile import Profile


def profile_block(profile: Profile) -> str:
    """Compact, stable JSON so instructions + profile form a cache-friendly prefix.

    Phone, email and image paths are never sent to the model (data minimisation)."""
    return profile.model_dump_json(
        exclude_none=True,
        exclude={
            "identity": {"photo": True, "contacts": {"phone": True, "email": True}},
            "education": {"__all__": {"badge"}},
        },
    )


def build_posting_prompt(profile: Profile, context: str, posting_text: str) -> str:
    """Profile and context first, posting last: all calls of a run share a cache-friendly prefix."""
    return "\n".join(
        [
            f"<candidate_profile>\n{profile_block(profile)}\n</candidate_profile>",
            f"<user_context>\n{_neutralise(context)}\n</user_context>",
            f"<job_posting>\n{_neutralise(posting_text)}\n</job_posting>",
        ]
    )


def _neutralise(value: str) -> str:
    return value.replace("<", "&lt;")


def extract_tag(prompt: str, name: str) -> str:
    """Inverse of `build_posting_prompt` for one tagged block (used by the offline model)."""
    match = re.search(rf"<{name}>\n(.*?)\n</{name}>", prompt, re.DOTALL)
    return match.group(1).replace("&lt;", "<") if match else ""
