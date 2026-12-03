"""The mutation gate fails unless every generated mutant was detected."""

import json
from pathlib import Path

import pytest
from scripts.check_mutation import main


pytestmark = pytest.mark.unit


def _stats(directory: Path, **counts: object) -> str:
    """A stats file like mutmut's, with ten killed mutants unless overridden."""
    values: dict[str, object] = {
        "killed": 10,
        "survived": 0,
        "total": 10,
        "no_tests": 0,
        "skipped": 0,
        "suspicious": 0,
        "timeout": 0,
        "check_was_interrupted_by_user": 0,
        "segfault": 0,
    }
    values.update(counts)
    path = directory / "stats.json"
    path.write_text(json.dumps(values), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(
    ("counts", "code"),
    [
        pytest.param({}, 0, id="all-killed"),
        pytest.param({"killed": 9, "timeout": 1}, 0, id="timeout-is-detected"),
        pytest.param({"killed": 9, "survived": 1}, 1, id="survivor"),
        pytest.param({"killed": 9, "no_tests": 1}, 1, id="untested"),
        pytest.param({"killed": 9, "suspicious": 1}, 1, id="suspicious"),
        pytest.param({"killed": 9, "segfault": 1}, 1, id="segfault"),
        pytest.param({"killed": 9, "skipped": 1}, 1, id="skipped"),
        pytest.param({"killed": 9}, 1, id="not-run"),
        pytest.param({"check_was_interrupted_by_user": 1}, 1, id="interrupted"),
        pytest.param({"killed": 0, "total": 0}, 1, id="nothing-generated"),
    ],
)
def test_gate(tmp_path: Path, counts: dict[str, int], code: int) -> None:
    """Exit status follows whether anything went undetected."""
    assert main([_stats(tmp_path, **counts)]) == code


def test_a_missing_stats_file_fails(tmp_path: Path) -> None:
    """No result is not a pass."""
    assert main([str(tmp_path / "absent.json")]) == 1
