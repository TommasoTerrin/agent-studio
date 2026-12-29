"""Validated agent inputs: one discriminated union of screening, tailoring and CV rendering."""

import uuid
from typing import Annotated, Any, Literal, Union, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    RootModel,
    Tag,
    create_model,
    field_validator,
)

from app.profile.schema import check_summary

POSTING_TEXT_MIN = 50
POSTING_TEXT_MAX = 20000
POSTING_LABEL_MAX = 200
CONTEXT_MAX = 4000
TAILOR_POSTING_INDEX_MAX = 30
KIND_TAGS: frozenset[str] = frozenset({"screen", "tailor", "render_cv", "draft"})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Posting(_Strict):
    text: str = Field(min_length=POSTING_TEXT_MIN, max_length=POSTING_TEXT_MAX)
    label: str = Field(default="", max_length=POSTING_LABEL_MAX)


class ScreeningInputBase(_Strict):
    kind: Literal["screen"] = "screen"
    postings: list[Posting]
    context: str = Field(default="", max_length=CONTEXT_MAX)


def screening_input_model(max_postings: int) -> type[ScreeningInputBase]:
    """The screening input with a cap of ``max_postings``, so `/agents` exposes `maxItems`."""
    model: Any = create_model(
        "ScreeningInput",
        __base__=ScreeningInputBase,
        postings=(list[Posting], Field(min_length=1, max_length=max_postings)),
    )
    return model


class TailorInput(_Strict):
    kind: Literal["tailor"]
    # A succeeded screening run of this conversation and owner.
    source_run_id: uuid.UUID
    # GroundedPosting.index: the posting's 1-based input position, not its rank.
    posting_index: int = Field(ge=1, le=TAILOR_POSTING_INDEX_MAX)


class RenderCvInputBase(_Strict):
    kind: Literal["render_cv"]
    # A succeeded tailor run of this conversation and owner.
    source_run_id: uuid.UUID
    summary: str
    headline: str

    @field_validator("summary")
    @classmethod
    def _summary_limits(cls, text: str) -> str:
        stripped = text.strip()
        if not stripped:
            raise ValueError("summary must not be blank")
        # CV limits only (at most 90 words / 650 chars); the 60-word minimum is a model rule.
        return check_summary(stripped)


def render_cv_input_model(headline_options: list[str]) -> type[RenderCvInputBase]:
    """The Create CV input whose `headline` is a `Literal` of the approved options."""
    headline: Any = Literal[tuple(headline_options)]  # type: ignore[valid-type]
    model: Any = create_model(
        "RenderCvInput",
        __base__=RenderCvInputBase,
        headline=(headline, ...),
    )
    return model


def _kind(value: object) -> str:
    """Tag discriminator defaulting to `screen`, so inputs stored without `kind` still validate."""
    if isinstance(value, BaseModel):
        return str(getattr(value, "kind", "screen"))
    if isinstance(value, dict):
        payload = cast(dict[str, object], value)
        return str(payload.get("kind", "screen"))
    return "screen"


def agent_input_model(max_postings: int, headline_options: list[str]) -> type[RootModel[Any]]:
    """`screen` | `tailor` | `render_cv` as a RootModel whose `.root` is the validated input."""
    screening = screening_input_model(max_postings)
    render_cv = render_cv_input_model(headline_options)
    union = Annotated[
        Union[  # noqa: UP007 - a runtime union of dynamically created models
            Annotated[screening, Tag("screen")],
            Annotated[TailorInput, Tag("tailor")],
            Annotated[render_cv, Tag("render_cv")],
        ],
        Discriminator(_kind),
    ]
    model: Any = create_model("AgentInput", __base__=RootModel[union])
    return model
