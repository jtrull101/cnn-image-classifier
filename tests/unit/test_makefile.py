"""Keeps the Makefile's targets, help text and referenced paths consistent."""

import os
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_MAKEFILE = (_ROOT / "Makefile").read_text(encoding="utf-8")
_TARGET = re.compile(r"^([a-z][a-z0-9-]*):(?!=)(.*)$", re.MULTILINE)
_TARGETS = dict(_TARGET.findall(_MAKEFILE))
_PHONY = re.search(r"^\.PHONY:(.*)$", _MAKEFILE, re.MULTILINE).group(1).split()
_REPO_PATH = re.compile(r"(?<![\w/.-])((?:apps|packages|tests|scripts)/[\w./-]+)")


@pytest.mark.parametrize("target", _PHONY)
def test_phony_target_is_defined(target: str) -> None:
    """Each name declared phony has a rule."""
    assert target in _TARGETS


@pytest.mark.parametrize("target", _TARGETS)
def test_target_has_a_description(target: str) -> None:
    """Each rule documents itself, which is what puts it in the help output."""
    assert "## " in _TARGETS[target]


@pytest.mark.parametrize("path", sorted(set(_REPO_PATH.findall(_MAKEFILE))))
def test_referenced_path_exists(path: str) -> None:
    """Recipes only point at files and directories that are in the repository."""
    if path == "apps/api/data/predictions.db":
        path = "apps/api"  # the database is created at runtime
    assert (_ROOT / path).exists()


@pytest.mark.parametrize(
    ("line", "listed"),
    [
        ("test-e2e: ## Run browser tests", True),
        ("build: build-api ## Build everything", True),
        ("internal:", False),
        ("VALUE := ## not a target", False),
    ],
)
def test_help_lists_only_documented_targets(tmp_path: Path, line: str, listed: bool) -> None:
    """The help script prints a target exactly when its rule carries a description."""
    makefile = tmp_path / "Makefile"
    makefile.write_text(f"{line}\n", encoding="utf-8")

    output = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "make_help.py"), str(makefile)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout

    assert bool(output.strip()) is listed


_TARGETS_RUNNING_CONTAINER_TESTS = [
    "test",
    "test-api",
    "test-coverage",
    "test-container",
    "test-integration",
    "test-parallel",
    "test-slow",
    "check",
]
_CONTAINER_CONFTEST = _ROOT / "apps" / "api" / "tests" / "integration" / "conftest.py"


def _prerequisites(target: str) -> list[str]:
    """Return the targets a rule depends on, without its help text."""
    return _TARGETS[target].split("##")[0].split()


@pytest.mark.parametrize("target", _TARGETS_RUNNING_CONTAINER_TESTS)
def test_container_tests_run_after_the_image_is_built(target: str) -> None:
    """A cold image build inside the first container test would use up its 300 s timeout."""
    assert "test-image" in _prerequisites(target)


def test_test_image_builds_what_the_container_tests_run() -> None:
    """The prebuilt image has the tag and Dockerfile that the container fixtures use."""
    settings = runpy.run_path(str(_CONTAINER_CONFTEST))

    commands = subprocess.run(
        ["make", "-n", "test-image"], cwd=_ROOT, check=True, capture_output=True, text=True
    ).stdout

    assert f"docker build -f {settings['_DOCKERFILE']} -t {settings['_IMAGE_TAG']} ." in commands


def test_test_image_is_skipped_without_docker(tmp_path: Path) -> None:
    """Without a Docker daemon the target reports it and succeeds, so the tests can skip."""
    docker = tmp_path / "docker"
    docker.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    docker.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}

    result = subprocess.run(
        ["make", "test-image"], cwd=_ROOT, env=env, check=False, capture_output=True, text=True
    )

    assert (result.returncode, "Docker not available" in result.stdout) == (0, True)


def _install_playwright(
    tmp_path: Path, apt_get: str | None, path_tools: tuple[str, ...] = ("make", "true")
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Run ``make install-playwright`` with stand-ins for the browser install and ``apt-get``.

    ``apt_get`` is the stand-in's script, which comes first on ``PATH``. None means a machine
    without ``apt-get``, so ``PATH`` holds only the tools in ``path_tools``.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in path_tools:
        (bin_dir / tool).symlink_to(shutil.which(tool))
    if apt_get is not None:
        (bin_dir / "apt-get").write_text(apt_get, encoding="utf-8")
        (bin_dir / "apt-get").chmod(0o755)
        # Pretends the package holds one library, extracted to the directory given after ``-x``.
        (bin_dir / "dpkg-deb").write_text(_EXTRACTS_ONE_LIBRARY, encoding="utf-8")
        (bin_dir / "dpkg-deb").chmod(0o755)
    libs = tmp_path / "libs"
    path = str(bin_dir) if apt_get is None else f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    result = subprocess.run(
        [
            "make",
            "install-playwright",
            "PLAYWRIGHT_BROWSER_CMD=true",
            f"PLAYWRIGHT_LIBS={libs}",
            f"PLAYWRIGHT_DEB_DIR={tmp_path / 'debs'}",
            f"PLAYWRIGHT_EXTRACT_DIR={tmp_path / 'extracted'}",
        ],
        cwd=_ROOT,
        env={**os.environ, "PATH": path},
        check=False,
        capture_output=True,
        text=True,
    )
    return result, libs


_EXTRACTS_ONE_LIBRARY = """#!/bin/sh
mkdir -p "$3/usr/lib/x86_64-linux-gnu"
touch "$3/usr/lib/x86_64-linux-gnu/libfake.so"
"""
_DOWNLOADS_ONE_PACKAGE = "#!/bin/sh\ntouch package.deb\n"
_DOWNLOAD_FAILS = "#!/bin/sh\necho 'E: Unable to locate package' >&2\nexit 100\n"


def test_install_playwright_copies_the_system_libraries(tmp_path: Path) -> None:
    """Where apt-get exists, the browser's system libraries end up on the library path."""
    result, libs = _install_playwright(tmp_path, _DOWNLOADS_ONE_PACKAGE)

    assert (result.returncode, (libs / "libfake.so").exists()) == (0, True)


def test_install_playwright_fails_when_the_download_fails(tmp_path: Path) -> None:
    """A package that cannot be downloaded must not look like a finished install."""
    result, _ = _install_playwright(tmp_path, _DOWNLOAD_FAILS)

    assert (result.returncode != 0, "Unable to locate package" in result.stderr) == (True, True)


def test_install_playwright_explains_what_to_do_without_apt_get(tmp_path: Path) -> None:
    """Without apt-get the system libraries are the user's to install, and the target says so."""
    result, _ = _install_playwright(tmp_path, apt_get=None)

    assert (result.returncode, "apt-get not found" in result.stdout) == (0, True)


def test_check_includes_the_security_scan() -> None:
    """The full check scans for secrets, vulnerable dependencies and insecure code too."""
    assert "security" in _TARGETS["check"].split("##")[0].split()


@pytest.mark.parametrize(
    "goals",
    [("check",), ("test-image", "check"), ("check", "test-image")],
    ids=["check-alone", "image-first", "check-first"],
)
def test_check_shares_its_own_image_until_every_worker_finishes(goals: tuple[str, ...]) -> None:
    """All workers use the current build without colliding with a concurrent check."""
    images = set()
    for _ in range(2):
        commands = subprocess.run(
            ["make", "-n", *goals], cwd=_ROOT, check=True, capture_output=True, text=True
        ).stdout
        build = re.search(r"docker build .* -t (\S+) \.", commands)
        assert build
        assert commands.index("bash scripts/security.sh") < build.start()
        assert commands.index("uv run mkdocs build --strict") < build.start()
        image = build.group(1)
        assert f"CLASSIFIER_CHECK_IMAGE={image} bash scripts/run-pre-commit.sh" in commands
        assert f"docker image rm {image}" in commands
        images.add(image)
    assert len(images) == 2


def test_container_target_requires_docker_and_uses_private_image() -> None:
    """Run the marked image suite with a fresh build and release only its own tag."""
    tags = set()
    for _ in range(2):
        commands = subprocess.run(
            ["make", "-n", "test-container"], cwd=_ROOT, check=True, capture_output=True, text=True
        ).stdout
        build = re.search(r"docker build .* -t (\S+) \.", commands)
        assert build
        tag = build.group(1)
        assert "docker info" in commands[: build.start()]
        assert f"CLASSIFIER_CHECK_IMAGE={tag} uv run python -m pytest" in commands
        assert "-m image" in commands
        assert f"docker image rm {tag}" in commands
        tags.add(tag)
    assert len(tags) == 2


@pytest.mark.parametrize(
    ("fault", "expected"),
    [
        ("none", ("info", "build", "pytest", "remove")),
        ("info", ("info",)),
        ("build", ("info", "build")),
        ("pytest", ("info", "build", "pytest", "remove")),
        ("remove", ("info", "build", "pytest", "remove")),
    ],
)
def test_container_failure_handling(tmp_path: Path, fault: str, expected: tuple[str, ...]) -> None:
    """Fail at the broken step and release the private tag even when pytest fails."""
    steps = tmp_path / "steps"
    for tool, command in (
        ("docker", 'step="$1"; if [ "$1" = image ]; then step=remove; fi'),
        ("uv", "step=pytest"),
    ):
        executable = tmp_path / tool
        executable.write_text(
            f'#!/bin/sh\n{command}\necho "$step" >> "$STEPS"\ntest "$step" != "$FAULT"\n',
            encoding="utf-8",
        )
        executable.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "STEPS": str(steps),
        "FAULT": fault,
    }
    result = subprocess.run(
        ["make", "test-container"], cwd=_ROOT, env=env, check=False, capture_output=True, text=True
    )
    assert (result.returncode == 0) == (fault == "none")
    assert tuple(steps.read_text(encoding="utf-8").splitlines()) == expected


@pytest.mark.parametrize(
    ("target", "expected_tag"),
    [
        (["image-without-models"], "img-classifier-api:without-models"),
        (["image-without-models", "EMPTY_IMAGE=example:isolated"], "example:isolated"),
    ],
    ids=["standalone-build", "private-fixture-tag"],
)
def test_weight_free_build(target: list[str], expected_tag: str) -> None:
    """Build from the production Dockerfile with the explicit model opt-out."""
    commands = subprocess.run(
        ["make", "--no-print-directory", "-n", *target],
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert commands.strip() == (
        f"docker build -f apps/api/Dockerfile --build-arg BUNDLE_MODELS=false -t {expected_tag} ."
    )
