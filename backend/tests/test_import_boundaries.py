"""Architecture boundaries enforced by parsing imports (no importing of app code)."""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

FORBIDDEN: dict[str, tuple[str, ...]] = {
    "agents": ("app.modules",),
    "profile": ("app.agents", "app.modules", "app.api", "app.db", "app.models"),
}


def _imported_modules(source: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def find_violations(package: str, source: str) -> list[str]:
    """Return the forbidden modules that ``source`` (inside app/<package>) imports."""
    forbidden = FORBIDDEN[package]
    return sorted(
        module
        for module in _imported_modules(source)
        if any(module == f or module.startswith(f + ".") for f in forbidden)
    )


def test_checker_flags_offending_source() -> None:
    assert find_violations("agents", "from app.modules.credits import CreditService") == [
        "app.modules.credits"
    ]
    assert find_violations("profile", "import app.db.session\nimport sqlite3") == ["app.db.session"]
    assert find_violations("profile", "from app.core.settings import Settings") == []


def test_package_boundaries_hold() -> None:
    problems: list[str] = []
    for package in FORBIDDEN:
        for path in sorted((APP / package).rglob("*.py")):
            for module in find_violations(package, path.read_text(encoding="utf-8")):
                problems.append(f"{path.relative_to(APP)} imports {module}")
    assert not problems, problems
