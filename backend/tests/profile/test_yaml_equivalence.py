"""One-off proof (design decision 7): PyYAML and ruamel.yaml load the committed profiles equally.

Deleted in task 1.4, when PyYAML leaves the dependency set.
"""

from pathlib import Path
from typing import Protocol, cast

import pytest
import yaml
from ruamel.yaml import YAML

from app.profile.schema import Profile

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
COMMITTED = ["TEMPLATE.yaml", "example.synthetic.yaml", "tommaso-terrin.public.yaml"]


class _RoundTrip(Protocol):
    def load(self, stream: str) -> object: ...


def _to_plain(value: object) -> object:
    if isinstance(value, dict):
        return {str(k): _to_plain(v) for k, v in cast("dict[object, object]", value).items()}
    if isinstance(value, list):
        return [_to_plain(v) for v in cast("list[object]", value)]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@pytest.mark.parametrize("name", COMMITTED)
def test_pyyaml_and_ruamel_load_the_same_profile(name: str) -> None:
    text = (PROFILES / name).read_text(encoding="utf-8")
    rt = cast("_RoundTrip", YAML(typ="rt"))
    from_pyyaml = Profile.model_validate(yaml.safe_load(text))
    from_ruamel = Profile.model_validate(_to_plain(rt.load(text)))
    assert from_pyyaml == from_ruamel
