"""The licence gate runs wherever the security scan runs, with a pinned runner library."""

import re
import tomllib
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]


def test_the_security_scan_runs_the_licence_gate() -> None:
    """`make security` (and so the Security Scan job) fails on a disallowed licence."""
    script = (_ROOT / "scripts" / "security.sh").read_text(encoding="utf-8")

    assert "bash scripts/licences.sh" in script


def test_make_licenses_runs_the_same_runner() -> None:
    """One command locally and in CI."""
    makefile = (_ROOT / "Makefile").read_text(encoding="utf-8")

    assert re.search(r"^licenses: ##.*\n\t@bash scripts/licences\.sh$", makefile, re.MULTILINE)


def test_the_runner_pins_the_httpx_the_lock_resolves() -> None:
    """The isolated environment uses exactly the locked version, not a floating one."""
    runner = (_ROOT / "scripts" / "licences.sh").read_text(encoding="utf-8")
    lock = tomllib.loads((_ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = next(p["version"] for p in lock["package"] if p["name"] == "httpx")

    assert f'HTTPX="httpx=={locked}"' in runner
