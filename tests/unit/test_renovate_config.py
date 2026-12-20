"""Guards the Renovate rules that protect choices upgrades must not override."""

import json
import re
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


_ROOT = Path(__file__).parents[2]
_PYTHON_SOURCE = "python-version"


@pytest.mark.parametrize(
    "relative",
    ("Makefile", ".github/workflows/ci-pipeline.yml", ".github/workflows/pr-checks.yml"),
)
def test_python_manager_finds_every_build_pin(relative: str) -> None:
    """Extract every full interpreter version once, including repeated installs."""
    managers = [
        manager
        for manager in _CONFIG.get("customManagers", [])
        if manager.get("datasourceTemplate") == _PYTHON_SOURCE
        and any(re.search(pattern[1:-1], relative) for pattern in manager["managerFilePatterns"])
    ]
    assert len(managers) == 1
    manager = managers[0]
    assert manager["customType"] == "regex"
    assert manager["depNameTemplate"] == "python"
    assert manager["versioningTemplate"] == "python"
    source = (_ROOT / relative).read_text(encoding="utf-8")
    expected = re.findall(r"\b3\.(?:12|13)\.\d+\b", source)
    assert expected
    # Renovate uses JavaScript capture syntax. Python spells the same named group differently.
    actual = [
        match["currentValue"]
        for pattern in manager["matchStrings"]
        for match in re.finditer(pattern.replace("(?<currentValue>", "(?P<currentValue>"), source)
    ]
    assert sorted(actual) == sorted(expected)


@pytest.mark.parametrize(("series", "other"), (("3.12", "3.13"), ("3.13", "3.12")))
def test_python_updates_keep_each_matrix_minor(series: str, other: str) -> None:
    """Only patch releases on the original minor may replace an interpreter pin."""
    rules = [
        rule
        for rule in _rules("matchDatasources", _PYTHON_SOURCE)
        if re.search(rule["matchCurrentVersion"][1:-1], f"{series}.1")
    ]
    assert len(rules) == 1
    allowed = re.compile(rules[0]["allowedVersions"][1:-1])
    assert allowed.search(f"{series}.20")
    assert not allowed.search(f"{other}.20")
    assert not allowed.search("3.14.0")
    assert not allowed.search(f"{series}.21rc1")


def test_html_manager_refreshes_integrity() -> None:
    """Require a digest when a dashboard dependency is added or updated."""
    html = _CONFIG.get("html", {})
    assert html.get("pinDigests") is True
    assert html["digest"]["enabled"] is True
