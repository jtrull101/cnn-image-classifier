"""Checks that the installed pytest and pytest-xdist still honour ``xdist_group``.

pytest 9.2.0 with pytest-xdist 3.8.0 ignores groups without any warning, which made every worker
build its own copy of the API image.
"""

import subprocess
import sys
from pathlib import Path

import pytest


pytestmark = [pytest.mark.unit, pytest.mark.smoke]

_GROUPED_TESTS = """\
import pytest

pytestmark = pytest.mark.xdist_group("shared")


def test_first():
    pass


def test_second():
    pass
"""


def test_loadgroup_applies_group_names(tmp_path: Path) -> None:
    """With ``--dist=loadgroup``, xdist tags each grouped test ID with its group name."""
    (tmp_path / "test_grouped.py").write_text(_GROUPED_TESTS, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")

    output = subprocess.run(
        [sys.executable, "-m", "pytest", "-c", "pytest.ini", "-n", "2", "--dist=loadgroup", "-v"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout

    assert "test_first@shared" in output
    assert "test_second@shared" in output
