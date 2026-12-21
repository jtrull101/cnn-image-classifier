"""Tests that build the 13 GB image run in the Docker job, never beside other container tests.

Building it stalls the Docker daemon long enough that another test's fixture teardown timed out
after 60 s (nginx and OpenBao containers, in the same job, on a runner with one daemon).
"""

import ast
import os
import subprocess
from pathlib import Path

import pytest
import yaml


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_WORKFLOWS = _ROOT / ".github" / "workflows"
# Fixtures and commands that build or start the application image.
_SHARED_IMAGE_FIXTURES = ("built_image", "run_api", "api_server")
_IMAGE_TRIGGERS = (*_SHARED_IMAGE_FIXTURES, "start_api", "--build")
_SHARED_IMAGE_GROUP = 'xdist_group("live_api")'
_IMAGE_MARK = "image"


def _test_modules() -> list[Path]:
    """Every test module in the repository, outside the virtual environments and worktrees."""
    found = [*_ROOT.glob("apps/**/test_*.py"), *_ROOT.glob("tests/**/test_*.py")]
    return sorted(path for path in found if ".venv" not in path.parts)


def _module_marks(path: Path) -> set[str]:
    """Names of the pytest marks in the module's `pytestmark` list."""
    marks: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets
        ):
            marks.update(
                child.attr
                for child in ast.walk(node.value)
                if isinstance(child, ast.Attribute) and isinstance(child.value, ast.Attribute)
            )
    return marks


def _builds_the_image(path: Path) -> bool:
    """Whether an integration module uses the image fixtures or builds with Compose."""
    source = path.read_text(encoding="utf-8")
    return "integration" in _module_marks(path) and any(
        trigger in source for trigger in _IMAGE_TRIGGERS
    )


def test_the_image_tests_are_found() -> None:
    """Guards the scan below: it must see the modules this rule is about."""
    names = {path.name for path in _test_modules() if _builds_the_image(path)}

    assert {
        "test_live_api.py",
        "test_json_logs_image.py",
        "test_compute_device_image.py",
        "test_image_contents.py",
        "test_gpu_compose.py",
        "test_keycloak_stack.py",
    } == names


@pytest.mark.parametrize(
    "module",
    [path for path in _test_modules() if _builds_the_image(path)],
    ids=lambda path: path.name,
)
def test_modules_that_build_the_image_carry_the_image_mark(module: Path) -> None:
    """The mark is what keeps them out of the job that runs the other container tests."""
    assert _IMAGE_MARK in _module_marks(module)


@pytest.mark.parametrize(
    "module",
    [
        path
        for path in _test_modules()
        if _builds_the_image(path)
        and any(fixture in path.read_text(encoding="utf-8") for fixture in _SHARED_IMAGE_FIXTURES)
    ],
    ids=lambda path: path.name,
)
def test_modules_that_share_the_image_run_on_one_worker(module: Path) -> None:
    """A worker removes the image when it finishes, even while another still needs it."""
    assert _SHARED_IMAGE_GROUP in module.read_text(encoding="utf-8")


def _workflow(name: str) -> dict[str, dict[str, object]]:
    """A parsed workflow file."""
    return yaml.safe_load((_WORKFLOWS / name).read_text(encoding="utf-8"))


def _run_commands(job: dict[str, object]) -> list[str]:
    """The shell commands of a job's steps."""
    return [step["run"] for step in job["steps"] if "run" in step]


def test_quality_gates_leave_the_image_tests_out() -> None:
    """Quality Gates run the container tests side by side on one daemon."""
    commands = _run_commands(_workflow("pr-checks.yml")["jobs"]["quality-gates"])

    full_suite = next(c for c in commands if "--cov=packages" in c)

    assert "not image" in full_suite


def test_the_docker_job_runs_the_image_tests_alone() -> None:
    """Its own runner and daemon, one worker, so nothing else competes for the daemon."""
    commands = _run_commands(_workflow("ci-pipeline.yml")["jobs"]["docker-check"])

    image_run = next(c for c in commands if "-m image" in c)

    assert "-n0" in image_run


@pytest.mark.parametrize("failure", ["none", "image", "not image"])
def test_local_check_isolates_image_tests(tmp_path: Path, failure: str) -> None:
    """Separate Docker-heavy phases, combine their coverage and report either failure."""
    runner = tmp_path / "uv"
    runner.write_text(
        """#!/bin/sh
if [ "$2" = python ]; then
    echo "$@" >> "$COMMANDS"
    while [ "$1" != "-m" ] || [ "$2" = pytest ]; do
        if [ "$#" = 0 ]; then exit 2; fi
        shift
    done
    test "$2" != "$FAILURE"
fi
""",
        encoding="utf-8",
    )
    runner.chmod(0o755)
    commands = tmp_path / "commands"
    result = subprocess.run(
        ["bash", "scripts/run-pre-commit.sh"],
        cwd=_ROOT,
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "COMMANDS": str(commands),
            "FAILURE": failure,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == (failure == "none")
    regular, image = commands.read_text(encoding="utf-8").splitlines()
    assert "-m not image" in regular
    assert "--cov-append" not in regular
    assert "-m image" in image
    assert "--cov-append" in image
    for invocation in (regular, image):
        assert "--cov=packages --cov=apps" in invocation
