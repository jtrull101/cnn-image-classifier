"""The committed hook, run by Git with the real gitleaks, blocks a staged secret."""

import random
import shutil
import string
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.integration

HOOKS = Path(__file__).resolve().parents[2] / ".githooks"
# GitHub personal access tokens are 36 characters after the prefix.
TOKEN_BODY_LENGTH = 36


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run git in `repo`, capturing output."""
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        check=check,
        capture_output=True,
        text=True,
    )


def _repo_with_hook(tmp_path: Path) -> Path:
    """A repository using the committed hook, with a `make` that passes format and lint."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    shutil.copytree(HOOKS, repo / ".githooks")
    _git(repo, "config", "core.hooksPath", ".githooks")
    (repo / "Makefile").write_text("format-check lint:\n\t@true\n")
    return repo


def _fake_token() -> str:
    """Build a token-shaped value at run time, so no secret-like string sits in this file."""
    alphabet = string.ascii_letters + string.digits
    rng = random.Random(7)  # seeded: the same token every run, but varied enough to look real
    body = "".join(rng.choice(alphabet) for _ in range(TOKEN_BODY_LENGTH))
    return f"ghp_{body}"


def test_a_staged_secret_blocks_the_commit(tmp_path: Path) -> None:
    """Negative: the commit is refused and the value is never printed."""
    repo = _repo_with_hook(tmp_path)
    token = _fake_token()
    (repo / "settings.py").write_text(f'github_token = "{token}"\n')
    _git(repo, "add", "settings.py")

    done = _git(repo, "commit", "-q", "-m", "chore: add settings", check=False)

    output = done.stdout + done.stderr
    assert done.returncode != 0
    assert "leaks found" in output  # blocked by the scan, not by a missing tool
    assert token not in output


def test_a_clean_change_commits(tmp_path: Path) -> None:
    """Positive: with nothing secret staged the hook lets the commit through."""
    repo = _repo_with_hook(tmp_path)
    (repo / "notes.txt").write_text("nothing secret here\n")
    _git(repo, "add", "notes.txt")

    done = _git(repo, "commit", "-q", "-m", "chore: add notes", check=False)

    assert done.returncode == 0, done.stderr
