"""The client SDK and the breaking-change check are pinned, committed and run in CI."""

import json
import re
import subprocess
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
    """Every input belongs to src and a built SDK must mirror it exactly in dist."""
    source = _SDK / "src"
    output = _SDK / "dist"
    sources = set(source.rglob("*.ts"))
    assert sources
    expected = set(sources)
    if output.exists():
        modules = {output / path.relative_to(source) for path in sources}
        expected.update(path.with_suffix(".d.ts") for path in modules)
        assert set(output.rglob("*.js")) == {path.with_suffix(".js") for path in modules}

    actual = {path for path in _SDK.rglob("*.ts") if "node_modules" not in path.parts}
    assert actual == expected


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


# --- publishing -------------------------------------------------------------------------------

_REGISTRY = "https://npm.pkg.github.com"
_WORKFLOW = Path(".github") / "workflows" / "publish-sdk.yml"
_CHECK_TAG = _ROOT / "scripts" / "check_sdk_tag.sh"


def _manifest() -> dict[str, object]:
    return json.loads((_SDK / "package.json").read_text(encoding="utf-8"))


def test_the_package_is_publishable_under_the_repository_owner_scope() -> None:
    """GitHub Packages only accepts a scope equal to the owner of the repository."""
    manifest = _manifest()
    assert manifest["name"] == "@jtrull101/api-client"
    assert "private" not in manifest
    assert manifest["publishConfig"] == {"registry": _REGISTRY}


def test_the_package_ships_only_the_compiled_output() -> None:
    manifest = _manifest()
    assert manifest["files"] == ["dist"]
    assert manifest["types"] == "./dist/index.d.ts"
    assert manifest["module"] == "./dist/index.js"
    assert manifest["sideEffects"] is False


def test_the_build_emits_partially_compiled_declarations() -> None:
    """Partial compilation is what lets the consuming app's Angular linker finish the job."""
    config = json.loads((_SDK / "tsconfig.build.json").read_text(encoding="utf-8"))
    assert config["extends"] == "./tsconfig.json"
    assert config["compilerOptions"]["noEmit"] is False
    assert config["compilerOptions"]["declaration"] is True
    assert config["angularCompilerOptions"]["compilationMode"] == "partial"


def test_the_build_output_is_not_committed() -> None:
    assert "sdk/typescript/dist" in _read(".gitignore").splitlines()


def test_sdk_build_compiles_the_distributable() -> None:
    rule = re.search(r"^sdk-build: ##.*\n((?:\t.*\n)+)", _read("Makefile"), re.MULTILINE)
    assert rule is not None
    assert "npm run build" in rule.group(1)
    scripts = _manifest()["scripts"]
    assert isinstance(scripts, dict)
    assert "build" in scripts


def test_the_generator_names_the_published_package() -> None:
    assert f'PACKAGE_NAME="{_manifest()["name"]}"' in _read("scripts", "generate_sdk.sh")


def test_the_release_workflow_publishes_on_an_sdk_version_tag() -> None:
    workflow = _read(str(_WORKFLOW))
    assert re.search(r"tags:\s*\n\s*- ['\"]?sdk-v\*", workflow)
    assert "packages: write" in workflow
    assert "make sdk-check" in workflow and "make sdk-build" in workflow
    assert "scripts/check_sdk_tag.sh" in workflow
    assert "npm publish" in workflow
    assert "NODE_AUTH_TOKEN: ${{ secrets.GITHUB_TOKEN }}" in workflow
    assert _REGISTRY in workflow


def test_the_release_workflow_pins_every_action_by_sha() -> None:
    uses = re.findall(r"uses: (\S+) # (v\d+\.\d+\.\d+)", _read(str(_WORKFLOW)))
    assert uses
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action) for action, _ in uses)
    assert len(uses) == _read(str(_WORKFLOW)).count("uses:")


def _check_tag(tag: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_CHECK_TAG), tag],
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_tag_matching_the_manifest_version_passes() -> None:
    assert _check_tag(f"sdk-v{_manifest()['version']}").returncode == 0


@pytest.mark.parametrize(
    "tag",
    ["sdk-v99.0.0", "v0.2.0", "sdk-v", "sdk-v0.2", "", "sdk-v0.2.0-rc1", "refs/tags/sdk-v0.2.0"],
)
def test_a_tag_that_does_not_match_the_manifest_version_is_refused(tag: str) -> None:
    result = _check_tag(tag)
    assert result.returncode == 1
    assert "sdk-v" in result.stderr
