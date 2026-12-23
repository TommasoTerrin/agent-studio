"""Draft prompt construction: the description is untrusted data in its own delimited block."""

from pathlib import Path

from app.agents.screening.prompt import extract_tag, neutralise

INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text(encoding="utf-8")
DESCRIPTION_TAG = "workout_description"


def build_draft_prompt(description: str) -> str:
    """The whole user prompt: the description only, inside `<workout_description>` as data."""
    return f"<{DESCRIPTION_TAG}>\n{neutralise(description)}\n</{DESCRIPTION_TAG}>"


def extract_description(prompt: str) -> str:
    """Inverse of `build_draft_prompt` (used by the offline test model)."""
    return extract_tag(prompt, DESCRIPTION_TAG)
