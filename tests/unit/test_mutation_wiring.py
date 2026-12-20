"""Mutation testing covers the hardware sizing, not only the API."""

import re
import tomllib
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]


def _mutmut() -> dict[str, list[str]]:
    text = (_ROOT / "packages" / "models" / "pyproject.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["tool"]["mutmut"]


def test_the_sizing_modules_are_mutated_by_their_tests() -> None:
    config = _mutmut()
    assert sorted(config["only_mutate"]) == [
        "img_classifier_models/hardware.py",
        "img_classifier_models/sizing.py",
    ]
    assert sorted(config["pytest_add_cli_args_test_selection"]) == [
        "tests/unit/test_hardware.py",
        "tests/unit/test_sizing.py",
    ]


def test_make_mutation_runs_and_checks_the_models_package() -> None:
    rule = re.search(
        r"^mutation: ##.*\n((?:\t.*\n)+)",
        (_ROOT / "Makefile").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert rule is not None
    recipe = rule.group(1)
    assert "$(MAKE) ui-mutation" in recipe
    assert "cd packages/models" in recipe
    assert "check_mutation.py mutants/mutmut-cicd-stats.json" in recipe
