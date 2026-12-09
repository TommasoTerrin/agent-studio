"""Request contract of `POST /conversations/{id}/messages`.

The structured `input` is authoritative; `message` is the UI message the client rendered
(a text summary of the brief) and is stored with the validated brief for re-rendering.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class UserMessageIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: Literal["user"]
    parts: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]], max_length=20)


class SendMessageIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = Field(default=None, max_length=200)
    message: UserMessageIn
    input: dict[str, Any]
