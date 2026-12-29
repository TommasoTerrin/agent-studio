"""Tests for the id generator (`app.profile.editing.ids`)."""

import re

from app.profile.editing.ids import new_detail_id, new_parent_id

ITEM_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DETAIL_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*\.[a-z0-9-]+$")


def test_first_detail_is_d1() -> None:
    assert new_detail_id("proj-1", live=[], retired=[]) == "proj-1.d1"


def test_detail_is_one_above_highest_live_or_retired() -> None:
    live = ["proj-1.d1", "proj-1.d2", "proj-2.d7"]
    retired = ["proj-1.d5"]
    assert new_detail_id("proj-1", live=live, retired=retired) == "proj-1.d6"


def test_deleted_detail_number_not_reused() -> None:
    # proj-1.d3 was deleted: only d1 and d2 are live, retired still holds d3.
    assert new_detail_id("proj-1", live=["proj-1.d1", "proj-1.d2"], retired=["proj-1.d3"]) == (
        "proj-1.d4"
    )


def test_other_parents_details_are_ignored() -> None:
    assert new_detail_id("proj-1", live=["proj-2.d9"], retired=["proj-2.d8"]) == "proj-1.d1"


def test_parent_slug_and_collision_suffix() -> None:
    assert new_parent_id("exp", "Acme — Backend Engineer", live=[], retired=[]) == (
        "exp-acme-backend-engineer"
    )
    assert new_parent_id("proj", "agent studio", live=["proj-agent-studio"], retired=[]) == (
        "proj-agent-studio-2"
    )


def test_retired_parent_id_not_reused() -> None:
    assert new_parent_id("proj", "Agent Studio", live=[], retired=["proj-agent-studio"]) == (
        "proj-agent-studio-2"
    )
    both = ["proj-agent-studio", "proj-agent-studio-2"]
    assert new_parent_id("proj", "Agent Studio", live=both, retired=["proj-agent-studio-2"]) == (
        "proj-agent-studio-3"
    )


def test_skill_group_kind_prefix() -> None:
    assert new_parent_id("skill", "Backend", live=[], retired=[]) == "skill-backend"


def test_non_ascii_label_slug() -> None:
    assert new_parent_id("exp", "Caffè & Sviluppo", live=[], retired=[]) == "exp-caffe-sviluppo"
    assert new_parent_id("proj", "日本語プロジェクト", live=[], retired=[]) == "proj-item"


def test_long_label_is_truncated() -> None:
    generated = new_parent_id("exp", "x" * 200, live=[], retired=[])
    assert len(generated) <= 50
    assert ITEM_ID.match(generated)
    assert generated == "exp-" + "x" * 40


def test_generated_ids_match_schema_patterns() -> None:
    assert ITEM_ID.match(new_parent_id("exp", "Senior Engineer at Acme Corp", [], []))
    assert ITEM_ID.match(new_parent_id("proj", "!!!", [], []))
    assert DETAIL_ID.match(new_detail_id("proj-1", ["proj-1.d1"], ["proj-1.d2"]))
