"""Deterministic offline workout draft for `AGENT_MODEL=test`.

A tiny parser of the description: enough for tests and E2E runs, never used with a real model.
"""

import re

from app.agents.workout.prompt import extract_description
from app.agents.workout.schemas import (
    EXERCISES_MAX,
    LOAD_MAX,
    NAME_MAX,
    REPS_MAX,
    REST_MAX,
    SECONDS_MAX,
    SETS_MAX,
    TITLE_MAX,
    ExerciseDraft,
    WorkoutModelOutput,
)

_EXERCISE_WORDS = (
    "bench",
    "press",
    "squat",
    "deadlift",
    "pull-up",
    "pullup",
    "chin-up",
    "push-up",
    "pushup",
    "dip",
    "plank",
    "curl",
    "row",
    "lunge",
    "run",
    "jog",
    "bike",
    "swim",
    "thrust",
    "raise",
    "extension",
    "crunch",
    "sit-up",
    "burpee",
    "kettlebell",
    "clean",
    "jerk",
    "carry",
    "hold",
    "stretch",
)
_SETS_TIME = re.compile(
    r"(?P<sets>\d+)\s*[x\u00d7]\s*(?P<seconds>\d+)\s*(?:secs?|seconds?|s)\b", re.IGNORECASE
)
_SETS_REPS = re.compile(
    r"(?P<sets>\d+)\s*[x\u00d7]\s*(?P<reps>\d+)(?:\s*[-\u2013]\s*(?P<reps_max>\d+))?",
    re.IGNORECASE,
)
_SETS_MAX = re.compile(r"(?P<sets>\d+)\s*[x\u00d7]\s*(?:max|amrap)\b", re.IGNORECASE)
_LOAD = re.compile(r"(?P<value>\d+(?:[.,]\d+)?)\s*kg\b", re.IGNORECASE)
_REST = re.compile(
    r"(?:\brest\s+)?(?P<value>\d+)\s*(?P<unit>minutes?|mins?|seconds?|secs?)\b",
    re.IGNORECASE,
)
_SUPERSET = re.compile(r"\bsupersets?\b", re.IGNORECASE)
_LEADING = re.compile(r"^(?:then|and|next)\s+", re.IGNORECASE)
_TITLE_SUFFIX = "Supersets were not represented."


def _fit(value: int, high: int) -> int | None:
    return value if 1 <= value <= high else None


def _seconds(value: str, unit: str) -> int | None:
    amount = int(value) * (60 if unit.lower().startswith("min") else 1)
    return amount if 0 <= amount <= REST_MAX else None


def _looks_like_exercise(text: str) -> bool:
    lowered = text.lower()
    return any(re.search(rf"\b{re.escape(word)}", lowered) for word in _EXERCISE_WORDS)


def _split_title(description: str) -> tuple[str, str]:
    lines = [line.strip() for line in description.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        head, sep, tail = line.partition(":")
        title = head.strip()
        rest = lines[index + 1 :]
        if sep:
            if title and len(title) <= TITLE_MAX and not re.search(r"\d", title):
                return title, "\n".join([tail, *rest])
            continue
        named_heading = (
            len(line) <= TITLE_MAX and not re.search(r"\d", line) and not _looks_like_exercise(line)
        )
        if named_heading:
            return line, "\n".join(rest)
        break
    return "Workout", description


def _items(text: str) -> list[str]:
    parts = re.split(r"[,;\n]+", text)
    return [part.strip() for part in parts if part.strip()]


def _name(text: str) -> str:
    cleaned = _LEADING.sub("", text.strip(" .;:-\u2014\u2013\t"))
    return cleaned.strip()[:NAME_MAX]


def _exercise(text: str) -> tuple[ExerciseDraft | None, int | None]:
    """The exercise of one item and, when the item states one, its rest in seconds."""
    remaining = text
    rest_s: int | None = None
    rest_match = _REST.search(remaining)
    if rest_match is not None:
        without = (remaining[: rest_match.start()] + remaining[rest_match.end() :]).strip(" .;:-")
        if rest_match.group("unit").lower().startswith("min") or "rest" in text.lower():
            rest_s = _seconds(rest_match.group("value"), rest_match.group("unit"))
            remaining = without

    time_match = _SETS_TIME.search(remaining)
    reps_match = _SETS_REPS.search(remaining)
    max_match = _SETS_MAX.search(remaining)
    kind = "reps"
    sets = reps_min = reps_max = seconds = None
    end = len(remaining)
    if time_match is not None:
        kind = "time"
        sets = _fit(int(time_match.group("sets")), SETS_MAX)
        seconds = _fit(int(time_match.group("seconds")), SECONDS_MAX)
        end = time_match.start()
    elif reps_match is not None:
        low = _fit(int(reps_match.group("reps")), REPS_MAX)
        high = _fit(int(reps_match.group("reps_max") or reps_match.group("reps")), REPS_MAX)
        sets = _fit(int(reps_match.group("sets")), SETS_MAX)
        reps_min, reps_max = low, high if high is not None and low is not None else None
        end = reps_match.start()
    elif max_match is not None:
        sets = _fit(int(max_match.group("sets")), SETS_MAX)
        end = max_match.start()

    name = _name(remaining[:end])
    if not name:
        return None, rest_s
    if kind == "reps" and sets is None and reps_min is None and not _looks_like_exercise(name):
        return None, rest_s
    load_match = _LOAD.search(remaining)
    load_kg: float | None = None
    if load_match is not None:
        value = float(load_match.group("value").replace(",", "."))
        load_kg = value if 0 <= value <= LOAD_MAX else None
    return (
        ExerciseDraft(
            name=name,
            kind=kind,
            sets=sets,
            reps_min=reps_min,
            reps_max=reps_max,
            seconds=seconds,
            load_kg=load_kg,
            rest_s=rest_s,
        ),
        rest_s,
    )


def make_test_draft(prompt: str) -> WorkoutModelOutput:
    """Parse the delimited description into a draft, or report that it is not a workout."""
    description = extract_description(prompt)
    superset = bool(_SUPERSET.search(description))
    title, body = _split_title(description)
    exercises: list[ExerciseDraft] = []
    for item in _items(body):
        if _SUPERSET.search(item):
            continue
        exercise, rest_s = _exercise(item)
        if rest_s is not None and exercise is None and exercises:
            exercises[-1].rest_s = rest_s
            continue
        if exercise is None:
            continue
        if len(exercises) == EXERCISES_MAX:
            break
        exercises.append(exercise)
    if not exercises:
        return WorkoutModelOutput(is_workout=False)
    remarks = [_TITLE_SUFFIX] if superset else []
    return WorkoutModelOutput(
        is_workout=True, title=title[:TITLE_MAX], exercises=exercises, remarks=remarks
    )
