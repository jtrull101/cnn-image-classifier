"""The coverage script fails whenever a coverage step fails, instead of reporting success."""

import os
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_SCRIPT = Path(__file__).parents[2] / "scripts" / "run_coverage.sh"
_PYTEST_FAILED = 3

# Stand-in for ``uv run python -m <module> <args>``: ``FAIL_STEP`` names the module or coverage
# subcommand that fails, and ``COVERAGE_FILE_NAME`` is the data file the test run leaves behind.
_FAKE_UV = """#!/usr/bin/env bash
step="$4"
[ "$4" = coverage ] && step="$5"
# Like real pytest, a failing run still leaves its coverage data behind.
[ "$step" = pytest ] && [ -n "$COVERAGE_FILE_NAME" ] && touch "$COVERAGE_FILE_NAME"
[ "$step" = "$FAIL_STEP" ] && exit "${FAIL_CODE:-1}"
exit 0
"""


def _run_script(
    tmp_path: Path, fail_step: str = "", coverage_file: str = ".coverage.1", fail_code: int = 1
) -> subprocess.CompletedProcess[str]:
    """Run the script in an empty directory with the fake ``uv`` first on ``PATH``."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    fake_uv.write_text(_FAKE_UV, encoding="utf-8")
    fake_uv.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAIL_STEP": fail_step,
        "FAIL_CODE": str(fail_code),
        "COVERAGE_FILE_NAME": coverage_file,
    }
    workdir = tmp_path / "work"
    workdir.mkdir()
    return subprocess.run(
        ["bash", str(_SCRIPT)], cwd=workdir, env=env, capture_output=True, text=True, check=False
    )


def test_succeeds_when_every_step_succeeds(tmp_path: Path) -> None:
    """The reference case: parallel data files are combined and every report is written."""
    assert _run_script(tmp_path).returncode == 0


@pytest.mark.parametrize("step", ["combine", "report", "html", "xml"])
def test_fails_when_a_coverage_step_fails(tmp_path: Path, step: str) -> None:
    """A step that cannot combine data or write a report must not leave a green run."""
    assert _run_script(tmp_path, fail_step=step).returncode != 0


def test_passes_on_the_pytest_exit_code(tmp_path: Path) -> None:
    """Failing tests still fail the script, after the reports are generated."""
    assert _run_script(tmp_path, fail_step="pytest", fail_code=_PYTEST_FAILED).returncode == (
        _PYTEST_FAILED
    )


def test_fails_when_no_coverage_data_was_written(tmp_path: Path) -> None:
    """Tests that leave no coverage data mean the run measured nothing."""
    assert _run_script(tmp_path, coverage_file="").returncode != 0


def test_accepts_a_single_coverage_file(tmp_path: Path) -> None:
    """A serial run writes one ``.coverage`` file, which needs no combining."""
    assert _run_script(tmp_path, coverage_file=".coverage").returncode == 0
