"""Guards the Renovate rules that protect choices upgrades must not override."""

import json
from pathlib import Path

import pytest


pytestmark = [pytest.mark.unit, pytest.mark.smoke]

_CONFIG = json.loads((Path(__file__).parents[2] / "renovate.json").read_text(encoding="utf-8"))


def _rules(key: str, value: str) -> list[dict]:
    return [rule for rule in _CONFIG["packageRules"] if value in rule.get(key, [])]


def test_supported_python_range_is_not_managed() -> None:
    """``rangeStrategy: pin`` would otherwise narrow ``requires-python`` to a single release."""
    assert [rule.get("enabled") for rule in _rules("matchDepTypes", "requires-python")] == [False]


def test_pytest_is_held_below_the_release_that_breaks_test_grouping() -> None:
    """pytest 9.2.0 with pytest-xdist 3.8.0 silently ignores ``xdist_group``."""
    assert [rule.get("allowedVersions") for rule in _rules("matchPackageNames", "pytest")] == [
        "<9.2"
    ]


_PUBLIC_POLICY = "github>jtrull101/renovate-config:renovate-policy"


def test_the_shared_policy_comes_from_a_public_repository() -> None:
    """The Mend app gives a public repository no access to a private preset, so Renovate stops."""
    assert _PUBLIC_POLICY in _CONFIG["extends"]
    assert not [preset for preset in _CONFIG["extends"] if "agentic-config" in preset]


def test_html_manager_refreshes_integrity() -> None:
    """Require a digest when a dashboard dependency is added or updated."""
    html = _CONFIG.get("html", {})
    assert html.get("pinDigests") is True
    assert html["digest"]["enabled"] is True
