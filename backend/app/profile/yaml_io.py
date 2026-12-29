"""Read and write profile YAML through one round-trip parser (design decision 7).

`ruamel.yaml` in round-trip mode keeps comments, key order, quoting and flow style, so loading and
dumping an unedited profile reproduces its bytes. The loader follows YAML 1.2 (`yes`/`no`/`on`/`off`
are strings). Errors are reported as position and problem only, never the offending line.
"""

import re
from collections.abc import Callable
from io import StringIO
from typing import Protocol, cast

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import MarkedYAMLError
from ruamel.yaml.reader import ReaderError

_MAPPING_INDENT = 2
_SEQUENCE_INDENT = 4
_SEQUENCE_OFFSET = 2
_LINE_WIDTH = 4096
_NULL_TAG = "tag:yaml.org,2002:null"
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")


class RoundTripYaml(Protocol):
    """The subset of ruamel's `YAML` used here (ruamel's own annotations are incomplete)."""

    def load(self, stream: str) -> object: ...

    def dump(self, data: object, stream: StringIO) -> None: ...


def _write_null(representer: object) -> object:
    """Represent `null` as the word the committed profiles use (ruamel emits an empty scalar)."""
    represent_scalar = getattr(representer, "represent_scalar", None)
    if not callable(represent_scalar):
        raise TypeError("representer has no represent_scalar")
    return cast("Callable[[str, str], object]", represent_scalar)(_NULL_TAG, "null")


def _null_representer(representer: object, _data: object) -> object:
    return _write_null(representer)


def _yaml() -> RoundTripYaml:
    """A round-trip parser/writer matching the layout of the committed profiles."""
    yaml_rt = YAML(typ="rt")
    yaml_rt.preserve_quotes = True
    yaml_rt.width = _LINE_WIDTH
    yaml_rt.indent(mapping=_MAPPING_INDENT, sequence=_SEQUENCE_INDENT, offset=_SEQUENCE_OFFSET)
    yaml_rt.allow_unicode = True
    representer = cast("object", yaml_rt.representer)
    add_representer = cast(
        "Callable[[type[None], Callable[[object, object], object]], object]",
        getattr(representer, "add_representer", None),
    )
    add_representer(type(None), _null_representer)
    return cast("RoundTripYaml", yaml_rt)


def load_yaml_text(text: str) -> object:
    """Parse YAML text into a ruamel round-trip tree. Raises `MarkedYAMLError` on a syntax error."""
    try:
        return _yaml().load(text)
    except ReaderError:
        # Not a MarkedYAMLError in ruamel: callers handle one error type.
        raise MarkedYAMLError(problem="unacceptable character in the file") from None


def to_plain(value: object) -> object:
    """Convert a round-trip tree to plain `dict`/`list`/`str`/`int`/`float`/`bool`/`None`."""
    if isinstance(value, dict):
        mapping = cast("dict[object, object]", value)
        return {str(key): to_plain(item) for key, item in mapping.items()}
    if isinstance(value, list):
        sequence = cast("list[object]", value)
        return [to_plain(item) for item in sequence]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


def dump_yaml(tree: object, newline: str = "\n") -> str:
    r"""Dump a round-trip tree, with `newline` (`\n` or `\r\n`) as the line separator."""
    buffer = StringIO()
    _yaml().dump(tree, buffer)
    text = buffer.getvalue()
    if newline != "\n":
        text = text.replace("\n", newline)
    return text


def line_ending(text: str) -> str:
    r"""The line separator used by `text`: `\r\n` when present, `\n` otherwise."""
    return "\r\n" if "\r\n" in text else "\n"


def yaml_error_position(exc: MarkedYAMLError) -> str:
    """Position and problem only: ruamel's own message quotes the offending profile line."""
    mark = cast("object", getattr(exc, "problem_mark", None))
    raw_problem = getattr(exc, "problem", None)
    problem = raw_problem if isinstance(raw_problem, str) and raw_problem else "syntax error"
    # ruamel quotes keys, values, tags and aliases in some messages: that is profile text.
    if problem.startswith("found duplicate key"):
        problem = "found duplicate key"
    else:
        problem = _QUOTED.sub("…", problem)
    line = getattr(mark, "line", None)
    column = getattr(mark, "column", None)
    if not isinstance(line, int) or not isinstance(column, int):
        return problem
    return f"line {line + 1}, column {column + 1}: {problem}"


def _anchor(node: object) -> str | None:
    anchor = cast("object", getattr(node, "anchor", None))
    value = cast("object", getattr(anchor, "value", None))
    return value if isinstance(value, str) and value else None


def _flow_style(node: object) -> bool:
    """True when a ruamel comment node is written in flow style (`[...]`, `{...}`)."""
    if not isinstance(node, CommentedMap | CommentedSeq):
        return False
    format_info = cast("object", getattr(node, "fa", None))
    flow_style = cast("object", getattr(format_info, "flow_style", None))
    if not callable(flow_style):
        return False
    return bool(flow_style())


def _holds_containers(sequence: list[object]) -> bool:
    return any(isinstance(item, dict | list) for item in sequence)


def has_unsupported_yaml(tree: object) -> bool:
    """True when the tree uses YAML the editor cannot merge safely (design decision 3).

    Unsupported: anchors, aliases (a node shared by two places), a flow mapping with content and a
    flow sequence containing mappings. The committed profiles' layout — flow sequences of scalars
    and empty flow collections — is supported.
    """
    seen: set[int] = set()

    def visit(node: object) -> bool:
        if _anchor(node) is not None:
            return True
        if isinstance(node, dict):
            mapping = cast("dict[object, object]", node)
            if id(mapping) in seen:
                return True
            seen.add(id(mapping))
            if mapping and _flow_style(mapping):
                return True
            return any(visit(item) for item in mapping.values())
        if isinstance(node, list):
            sequence = cast("list[object]", node)
            if id(sequence) in seen:
                return True
            seen.add(id(sequence))
            if _flow_style(sequence) and _holds_containers(sequence):
                return True
            return any(visit(item) for item in sequence)
        return False

    return visit(tree)
