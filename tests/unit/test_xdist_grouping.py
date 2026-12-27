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
from pathlib import Path

import pytest

pytestmark = pytest.mark.xdist_group("shared")


def test_first(worker_id: str) -> None:
    '''Record the worker assigned to the first grouped test.'''
    Path("first").write_text(worker_id, encoding="utf-8")


def test_second(worker_id: str) -> None:
    '''Record the worker assigned to the second grouped test.'''
    Path("second").write_text(worker_id, encoding="utf-8")
"""


# xdist 3.9 attaches group names in the controller, after workers collect plain IDs.
_SCHEDULER_REPORT = """\
def pytest_terminal_summary(terminalreporter):
    '''Report the IDs used to schedule work on the controller.'''
    scheduler = terminalreporter.config.pluginmanager.getplugin("dsession").sched
    for node_id in scheduler.collection:
        terminalreporter.write_line(node_id)
"""


def test_loadgroup_applies_group_names(tmp_path: Path) -> None:
    """With ``--dist=loadgroup``, xdist tags each grouped test ID with its group name."""
    (tmp_path / "conftest.py").write_text(_SCHEDULER_REPORT, encoding="utf-8")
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
    first_worker = (tmp_path / "first").read_text(encoding="utf-8")
    assert first_worker in {"gw0", "gw1"}
    assert (tmp_path / "second").read_text(encoding="utf-8") == first_worker
