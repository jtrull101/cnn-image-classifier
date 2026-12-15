"""The client SDK and the breaking-change check are pinned, committed and run in CI."""

import json
import re
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_SDK = _ROOT / "sdk" / "typescript"
_PINNED_IMAGE = re.compile(r"[\w./-]+:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}")
_EXACT_VERSION = re.compile(r"\d+\.\d+\.\d+")


def _read(*parts: str) -> str:
    return _ROOT.joinpath(*parts).read_text(encoding="utf-8")


@pytest.mark.parametrize("script", ["generate_sdk.sh", "api_breaking.sh"])
def test_a_tool_image_is_pinned_by_tag_and_digest(script: str) -> None:
    """Generators and diff tools run from images that cannot change under us."""
    images = re.findall(r'IMAGE="([^"]+)"', _read("scripts", script))
    assert len(images) == 1
    assert _PINNED_IMAGE.fullmatch(images[0])


@pytest.mark.parametrize(
    ("target", "script"),
    [
        ("sdk", "generate_sdk.sh"),
        ("sdk-check", "generate_sdk.sh"),
        ("api-breaking", "api_breaking.sh"),
    ],
)
def test_make_targets_run_the_scripts(target: str, script: str) -> None:
    """One command locally and in CI, each documented for `make help`."""
    rule = re.search(rf"^{target}: ##.*\n((?:\t.*\n)+)", _read("Makefile"), re.MULTILINE)
    assert rule is not None
    assert script in rule.group(1)


def test_the_sdk_has_build_and_check_targets() -> None:
    makefile = _read("Makefile")
    assert re.search(r"^sdk-build: ##", makefile, re.MULTILINE)
    assert re.search(r"^sdk-check: ##", makefile, re.MULTILINE)


def test_the_sdk_manifest_pins_every_dependency_exactly() -> None:
    """No ranges, as for every other dependency in the repository."""
    manifest = json.loads((_SDK / "package.json").read_text(encoding="utf-8"))
    pinned = {
        **manifest.get("dependencies", {}),
        **manifest.get("devDependencies", {}),
        **manifest.get("peerDependencies", {}),
    }
    assert pinned
    assert [n for n, v in pinned.items() if not _EXACT_VERSION.fullmatch(v)] == []


def test_the_sdk_installs_from_a_committed_lock_file() -> None:
    assert (_SDK / "package-lock.json").is_file()


@pytest.mark.parametrize("name", ["package.json", "tsconfig.json", "README.md"])
def test_the_generator_does_not_overwrite_a_hand_written_manifest(name: str) -> None:
    """The script drops the generator's own copy, so the pinned manifest is the only one."""
    removal = next(
        line
        for line in _read("scripts", "generate_sdk.sh").splitlines()
        if "rm -rf .openapi" in line
    )
    assert name in removal
    assert (_SDK / name).is_file()


def test_the_generated_code_is_marked_generated() -> None:
    attributes = _read(".gitattributes")
    assert "sdk/typescript/src/** linguist-generated" in attributes


def test_every_generated_source_file_is_under_src() -> None:
    sources = [p for p in _SDK.rglob("*.ts") if "node_modules" not in p.parts]
    assert sources
    assert [p for p in sources if "src" not in p.relative_to(_SDK).parts] == []


@pytest.mark.parametrize("make_target", ["sdk-check", "sdk-build", "api-breaking"])
def test_the_pull_request_workflow_runs_the_target(make_target: str) -> None:
    workflow = _read(".github", "workflows", "pr-checks.yml")
    assert f"make {make_target}" in workflow


def test_the_breaking_change_check_compares_against_the_base_branch() -> None:
    script = _read("scripts", "api_breaking.sh")
    assert "origin/main" in script and "apps/api/openapi.json" in script
    assert "--fail-on ERR" in script


@pytest.mark.parametrize("target", ["sdk", "sdk-check", "sdk-build", "api-breaking"])
def test_make_targets_are_phony(target: str) -> None:
    """`sdk` is also a directory, so without .PHONY make says 'up to date' and does nothing."""
    first_line = _read("Makefile").splitlines()[0]
    assert target in first_line.removeprefix(".PHONY:").split()
