"""Keeps the Makefile's targets, help text and referenced paths consistent."""

import re
import subprocess
import sys
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_MAKEFILE = (_ROOT / "Makefile").read_text(encoding="utf-8")
_TARGET = re.compile(r"^([a-z][a-z0-9-]*):(?!=)(.*)$", re.MULTILINE)
_TARGETS = dict(_TARGET.findall(_MAKEFILE))
_PHONY = re.search(r"^\.PHONY:(.*)$", _MAKEFILE, re.MULTILINE).group(1).split()
_REPO_PATH = re.compile(r"(?<![\w/.-])((?:apps|packages|tests|scripts)/[\w./-]+)")


@pytest.mark.parametrize("target", _PHONY)
def test_phony_target_is_defined(target: str) -> None:
    """Each name declared phony has a rule."""
    assert target in _TARGETS


@pytest.mark.parametrize("target", _TARGETS)
def test_target_has_a_description(target: str) -> None:
    """Each rule documents itself, which is what puts it in the help output."""
    assert "## " in _TARGETS[target]


@pytest.mark.parametrize("path", sorted(set(_REPO_PATH.findall(_MAKEFILE))))
def test_referenced_path_exists(path: str) -> None:
    """Recipes only point at files and directories that are in the repository."""
    if path == "apps/api/data/predictions.db":
        path = "apps/api"  # the database is created at runtime
    assert (_ROOT / path).exists()


@pytest.mark.parametrize(
    ("line", "listed"),
    [
        ("test-e2e: ## Run browser tests", True),
        ("build: build-api ## Build everything", True),
        ("internal:", False),
        ("VALUE := ## not a target", False),
    ],
)
def test_help_lists_only_documented_targets(tmp_path: Path, line: str, listed: bool) -> None:
    """The help script prints a target exactly when its rule carries a description."""
    makefile = tmp_path / "Makefile"
    makefile.write_text(f"{line}\n", encoding="utf-8")

    output = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "make_help.py"), str(makefile)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout

    assert bool(output.strip()) is listed
