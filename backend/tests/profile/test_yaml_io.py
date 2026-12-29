"""Tests for the ruamel round-trip YAML helpers (`app.profile.yaml_io`)."""

from pathlib import Path
from typing import cast

import pytest
from ruamel.yaml.error import MarkedYAMLError

from app.profile.yaml_io import (
    dump_yaml,
    has_unsupported_yaml,
    line_ending,
    load_yaml_text,
    to_plain,
    yaml_error_position,
)

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
COMMITTED = ["TEMPLATE.yaml", "example.synthetic.yaml", "tommaso-terrin.public.yaml"]


@pytest.mark.parametrize("name", COMMITTED)
def test_roundtrip_is_byte_identical(name: str) -> None:
    text = (PROFILES / name).read_text(encoding="utf-8")
    tree = load_yaml_text(text)
    assert dump_yaml(tree, line_ending(text)) == text


def test_yaml12_boolean_words_are_strings() -> None:
    tree = to_plain(load_yaml_text("items:\n  - no\n  - yes\n  - on\n  - off\n"))
    assert tree == {"items": ["no", "yes", "on", "off"]}


def test_crlf_input_stays_crlf() -> None:
    text = "summary: One line.\r\nexperience:\r\n  - id: exp-1\r\n"
    assert line_ending(text) == "\r\n"
    tree = load_yaml_text(text)
    assert dump_yaml(tree, line_ending(text)) == text


def test_lf_is_the_default_line_ending() -> None:
    assert line_ending("a: 1\n") == "\n"


def test_to_plain_returns_plain_types() -> None:
    tree = load_yaml_text("metadata:\n  version: 2\nitems:\n  - a\n  - 3\nflag: true\nnone: null\n")
    plain = to_plain(tree)
    assert plain == {"metadata": {"version": 2}, "items": ["a", 3], "flag": True, "none": None}
    assert isinstance(plain, dict)
    mapping = cast("dict[str, object]", plain)
    assert type(mapping["metadata"]) is dict
    assert type(mapping["items"]) is list


def test_syntax_error_names_position_only() -> None:
    text = "secret_canary_value: [1,\n  other: : bad\n"
    with pytest.raises(MarkedYAMLError) as info:
        load_yaml_text(text)
    message = yaml_error_position(info.value)
    assert message.startswith("line ")
    assert ", column " in message
    assert "secret_canary_value" not in message
    assert "other" not in message


def test_anchor_detection() -> None:
    assert has_unsupported_yaml(load_yaml_text("base: &b\n  x: 1\nother: *b\n"))


def test_flow_mapping_with_content_is_unsupported() -> None:
    assert has_unsupported_yaml(load_yaml_text("labels: {a: b}\n"))


def test_flow_sequence_of_mappings_is_unsupported() -> None:
    assert has_unsupported_yaml(load_yaml_text("experience: [{id: exp-1}]\n"))


def test_flow_scalar_sequence_and_empty_collections_are_supported() -> None:
    tree = load_yaml_text("items: [Python, FastAPI]\ndetails: []\nlabels: {}\n")
    assert not has_unsupported_yaml(tree)


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_profiles_are_supported(name: str) -> None:
    text = (PROFILES / name).read_text(encoding="utf-8")
    assert not has_unsupported_yaml(load_yaml_text(text))


def test_plain_tree_has_no_markers() -> None:
    assert not has_unsupported_yaml({"a": [1, 2], "b": {"c": None}})
