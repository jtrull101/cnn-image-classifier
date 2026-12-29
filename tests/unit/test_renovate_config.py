"""Guards the Renovate rules that protect choices upgrades must not override."""

import json
import re
from pathlib import Path

import pytest
import yaml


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


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('- {minor: "3.12", python-version: "3.12.16"}', ["3.12.16"]),
        ("run: uv python install 3.13.18", ["3.13.18"]),
        ("run: uv python install ${{ matrix.python-version }}", []),
        ("run: uv python install 3.13.18rc1", []),
        ("run: uv python install 3.13", []),
        ("# run: uv python install 3.13.18", []),
    ],
)
def test_renovate_extracts_python_pins(source: str, expected: list[str]) -> None:
    """Only complete workflow interpreter pins may be replaced."""
    assert _python_pins(source) == expected


def _python_pins(source: str) -> list[str]:
    """Translate Renovate's named capture syntax for Python's regex engine."""
    manager = next(
        item
        for item in _CONFIG.get("customManagers", [])
        if item.get("datasourceTemplate") == "python-version"
    )
    assert manager["customType"] == "regex"
    assert manager["managerFilePatterns"] == [r"/^\.github\/workflows\/[^/]+\.ya?ml$/"]
    assert manager["depNameTemplate"] == "python"
    assert manager["versioningTemplate"] == "semver"
    return [
        match["currentValue"]
        for pattern in manager["matchStrings"]
        for match in re.finditer(pattern.replace("(?<currentValue>", "(?P<currentValue>"), source)
    ]


@pytest.mark.parametrize("minor", ["3.12", "3.13"])
def test_renovate_preserves_python_minor(minor: str) -> None:
    """A patch update must keep the interpreter on its required check's minor line."""
    rules = _rules("matchDatasources", "python-version")
    matching = [rule for rule in rules if rule["matchCurrentVersion"] == f"{minor}.x"]
    assert [rule["allowedVersions"] for rule in matching] == [f"{minor}.x"]


@pytest.mark.parametrize(
    "workflow",
    sorted((Path(__file__).parents[2] / ".github/workflows").glob("*.yml")),
    ids=lambda path: path.name,
)
def test_all_workflow_pins_are_managed(workflow: Path) -> None:
    """Compare Renovate matches with independently parsed matrix and install steps."""
    source = workflow.read_text(encoding="utf-8")
    versions: list[str] = []
    for job in yaml.safe_load(source)["jobs"].values():
        matrix = job.get("strategy", {}).get("matrix", {})
        for entry in matrix.get("include", []):
            if "python-version" in entry:
                assert entry["python-version"].startswith(entry["minor"] + ".")
                versions.append(entry["python-version"])
        versions.extend(matrix.get("python-version", []))
        for step in job.get("steps", []):
            versions.extend(re.findall(r"uv python install (\d+\.\d+\.\d+)", step.get("run", "")))
    assert sorted(_python_pins(source)) == sorted(versions)
