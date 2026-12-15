"""The pre-commit hook runs the format check, the lint and the secret scan, and blocks on any."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".githooks" / "pre-commit"
INSTALLER = ROOT / "scripts" / "install_hooks.sh"

# A stand-in tool: records its arguments and fails when its name is in FAIL_TOOLS.
FAKE_TOOL = """#!/bin/sh
echo "$(basename "$0") $*" >> "$CALL_LOG"
case ",$FAIL_TOOLS," in *",$(basename "$0") $1,"*|*",$(basename "$0"),"*) exit 1;; esac
"""


def _git(cwd: Path, *args: str) -> str:
    """Run git in `cwd` and return its output."""
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _repo(tmp_path: Path) -> Path:
    """Create a repository whose PATH-visible make and gitleaks are recording stand-ins."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("make", "gitleaks"):
        script = bin_dir / tool
        script.write_text(FAKE_TOOL)
        script.chmod(0o755)
    return repo


def _run_hook(repo: Path, tmp_path: Path, fail_tools: str = "") -> tuple[int, list[str]]:
    """Run the hook in `repo`; return its exit code and the commands it ran."""
    log = tmp_path / "calls.log"
    log.touch()
    env = {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "CALL_LOG": str(log),
        "FAIL_TOOLS": fail_tools,
    }
    done = subprocess.run(
        ["sh", str(HOOK)], cwd=repo, env=env, capture_output=True, text=True, check=False
    )
    return done.returncode, log.read_text().splitlines()


def test_hook_is_committed_and_executable() -> None:
    """Git runs the hook directly, so it needs the executable bit."""
    assert HOOK.is_file()
    assert os.access(HOOK, os.X_OK)


def test_hook_runs_format_check_lint_and_the_staged_secret_scan(tmp_path: Path) -> None:
    """A clean tree passes and every check ran, the secret scan over staged changes only."""
    code, calls = _run_hook(_repo(tmp_path), tmp_path)
    assert code == 0
    assert calls == [
        "make format-check",
        "make lint",
        "gitleaks git --staged --redact --no-banner",
    ]


@pytest.mark.parametrize(
    "failing",
    ["make format-check", "make lint", "gitleaks"],
)
def test_any_failing_check_blocks_the_commit_after_running_all(
    tmp_path: Path, failing: str
) -> None:
    """One failure blocks the commit, yet the others still run so one pass shows everything."""
    code, calls = _run_hook(_repo(tmp_path), tmp_path, fail_tools=failing)
    assert code != 0
    assert len(calls) == 3


def test_a_missing_gitleaks_blocks_the_commit(tmp_path: Path) -> None:
    """The secret scan is never skipped silently."""
    repo = _repo(tmp_path)
    (tmp_path / "bin" / "gitleaks").unlink()
    # Only git and the fake make are visible, so the hook cannot find a real gitleaks.
    (tmp_path / "bin" / "git").symlink_to(shutil.which("git") or "git")
    env = {**os.environ, "PATH": str(tmp_path / "bin"), "CALL_LOG": "/dev/null"}
    done = subprocess.run(
        ["/bin/sh", str(HOOK)], cwd=repo, env=env, capture_output=True, text=True, check=False
    )
    assert done.returncode != 0
    assert "gitleaks" in done.stderr + done.stdout


def test_installer_points_git_at_the_committed_hooks_and_works_in_a_worktree(
    tmp_path: Path,
) -> None:
    """core.hooksPath is shared by every worktree; copying into .git/hooks was not."""
    repo = _repo(tmp_path)
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "chore: init",
    )
    worktree = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", str(worktree), "-b", "other")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "install_hooks.sh").write_text(INSTALLER.read_text())
    (repo / ".githooks").mkdir()
    (repo / ".githooks" / "pre-commit").write_text(HOOK.read_text())
    subprocess.run(
        ["bash", "scripts/install_hooks.sh"],
        cwd=worktree.parent / "repo",
        check=True,
        capture_output=True,
    )
    assert _git(repo, "config", "core.hooksPath") == ".githooks"
    assert _git(worktree, "config", "core.hooksPath") == ".githooks"


def test_the_old_copy_based_hook_is_gone() -> None:
    """One hook, one place: the unused copies under scripts/ are removed."""
    assert not (ROOT / "scripts" / "pre-commit").exists()
