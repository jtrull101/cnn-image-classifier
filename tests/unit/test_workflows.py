"""GitHub workflows must not hide failures or lack the permissions their steps need."""

import re
from pathlib import Path

import pytest
import yaml


pytestmark = pytest.mark.unit

_WORKFLOWS = sorted((Path(__file__).parents[2] / ".github" / "workflows").glob("*.yml"))
_HIDING_PATTERNS = ["continue-on-error", "|| true", "fail_ci_if_error: false"]


@pytest.mark.parametrize("pattern", _HIDING_PATTERNS)
@pytest.mark.parametrize("workflow", _WORKFLOWS, ids=lambda path: path.name)
def test_workflow_does_not_hide_failures(workflow: Path, pattern: str) -> None:
    """Steps that may fail without failing the run make a green check meaningless."""
    assert pattern not in workflow.read_text(encoding="utf-8")


def test_coverage_comment_can_write_to_the_pull_request() -> None:
    """The repository's default token is read-only, so the comment step needs write access."""
    workflow = yaml.safe_load((_WORKFLOWS[0].parent / "pr-checks.yml").read_text(encoding="utf-8"))

    permissions = workflow["jobs"]["quality-gates"]["permissions"]

    assert permissions == {"contents": "read", "pull-requests": "write"}


@pytest.mark.parametrize(
    ("event", "filters"),
    [
        pytest.param("push", {"branches": ["**"]}, id="all-branches-without-tags"),
        pytest.param("pull_request", {"branches": ["main", "develop"]}, id="pr-targets"),
        pytest.param("workflow_dispatch", None, id="manual-full-suite"),
    ],
)
def test_pipeline_triggers(event: str, filters: dict[str, list[str]] | None) -> None:
    """Cover nested branches while keeping release tags out of branch CI."""
    workflow = yaml.safe_load((_WORKFLOWS[0].parent / "ci-pipeline.yml").read_text("utf-8"))
    assert workflow[True][event] == filters


def test_pipeline_runs_the_security_scan() -> None:
    """Secrets, vulnerable dependencies and insecure code fail the build, not just local checks."""
    pipeline = yaml.safe_load((_WORKFLOWS[0].parent / "ci-pipeline.yml").read_text("utf-8"))

    steps = pipeline["jobs"]["security"]["steps"]

    assert any(step.get("run") == "make security" for step in steps)
    assert pipeline["jobs"]["security"]["steps"][0]["with"] == {"fetch-depth": 0}


def test_pipeline_builds_the_documentation() -> None:
    """Broken links and missing pages fail the build."""
    pipeline = yaml.safe_load((_WORKFLOWS[0].parent / "ci-pipeline.yml").read_text("utf-8"))

    assert any(step.get("run") == "make docs" for step in pipeline["jobs"]["docs"]["steps"])


def test_pipeline_scans_the_image_and_fails_on_every_serious_finding() -> None:
    """Awareness of every HIGH or CRITICAL CVE matters, so findings without a fix fail too."""
    pipeline = yaml.safe_load((_WORKFLOWS[0].parent / "ci-pipeline.yml").read_text("utf-8"))

    command = next(
        step["run"]
        for step in pipeline["jobs"]["image-scan"]["steps"]
        if "trivy" in step.get("run", "") and "--severity" in step["run"]
    )

    assert re.search(r"aquasec/trivy@sha256:[0-9a-f]{64}", command)
    assert "--severity HIGH,CRITICAL" in command
    assert "--exit-code 1" in command
    assert "--ignore-unfixed" not in command


@pytest.mark.parametrize("workflow", _WORKFLOWS, ids=lambda path: path.name)
def test_image_builds_do_not_export_their_layers_to_a_cache(workflow: Path) -> None:
    """Gigabytes of CUDA libraries are too much to upload: it stalled a CI build for 40 minutes
    and made ghcr refuse the cache layer when publishing."""
    jobs = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"].values()
    builds = [
        step.get("with", {})
        for job in jobs
        for step in job.get("steps", [])
        if "docker/build-push-action" in step.get("uses", "")
    ]

    assert [b for b in builds if "cache-to" in b or "cache-from" in b] == []


def test_publish_tags_every_image_with_its_full_commit() -> None:
    """Consumers can pin an exact build by tag; `latest` moves with every merge."""
    publish = yaml.safe_load((_WORKFLOWS[0].parent / "publish.yml").read_text(encoding="utf-8"))

    tags = next(
        step["with"]["tags"]
        for step in publish["jobs"]["push"]["steps"]
        if "docker/metadata-action" in step.get("uses", "")
    )

    assert "type=sha,format=long" in tags
    assert "type=raw,value=latest" in tags


def _retag_workflow() -> dict[str, object]:
    """The manual workflow that adds a tag to a published image."""
    path = _WORKFLOWS[0].parent / "retag-image.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_retag_is_manual_and_may_only_write_packages() -> None:
    """Only a person starts it, and its token can do nothing but push to the registry."""
    workflow = _retag_workflow()

    assert set(workflow[True]) == {"workflow_dispatch"}  # PyYAML reads the key `on` as True
    assert workflow["jobs"]["retag"]["permissions"] == {"packages": "write", "contents": "read"}


def test_retag_passes_inputs_through_the_environment_and_validates_them() -> None:
    """Inputs interpolated into the script would let a dispatcher run commands with the token."""
    step = next(s for s in _retag_workflow()["jobs"]["retag"]["steps"] if "run" in s)

    assert "${{" not in step["run"]
    assert step["env"]["DIGEST"] == "${{ inputs.digest }}"
    assert step["env"]["TAG"] == "${{ inputs.tag }}"
    for guard in ("sha256:[0-9a-f]{64}", "latest is moved", "already exists"):
        assert guard in step["run"]


def _jobs_caching_uv_by_hand() -> list[tuple[str, str, list[dict[str, object]]]]:
    """(workflow, job, steps) for each job whose own cache step already holds `~/.cache/uv`."""
    jobs = []
    for workflow in _WORKFLOWS:
        for name, job in yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"].items():
            steps = job.get("steps", [])
            if any(
                "actions/cache" in step.get("uses", "")
                and "~/.cache/uv" in step.get("with", {}).get("path", "")
                for step in steps
            ):
                jobs.append((workflow.name, name, steps))
    return jobs


@pytest.mark.parametrize(
    ("steps"),
    [steps for _, _, steps in _jobs_caching_uv_by_hand()],
    ids=[f"{workflow}:{job}" for workflow, job, _ in _jobs_caching_uv_by_hand()],
)
def test_uv_dependencies_are_cached_once_per_job(steps: list[dict[str, object]]) -> None:
    """setup-uv caches `~/.cache/uv` by default; restoring the same 3.6 GB twice cost about 85
    seconds per job and pushed the repository's caches over GitHub's 10 GB limit."""
    setup = next(step for step in steps if "astral-sh/setup-uv" in step.get("uses", ""))

    assert setup["with"]["enable-cache"] is False


@pytest.mark.parametrize(
    ("workflow", "job"),
    [("ci-pipeline.yml", "full-test"), ("pr-checks.yml", "quality-gates")],
)
def test_full_suite_installs_gitleaks_before_hook_tests(workflow: str, job: str) -> None:
    """Both full suites exercise the installed pre-commit hook with real Gitleaks."""
    pipeline = yaml.safe_load((_WORKFLOWS[0].parent / workflow).read_text("utf-8"))
    steps = pipeline["jobs"][job]["steps"]
    suite = next(
        i for i, step in enumerate(steps) if step.get("name") == "Run full test suite with coverage"
    )
    assert any(step.get("run") == "bash scripts/install_gitleaks.sh" for step in steps[:suite])


def test_branch_build_verifies_rpc_artifacts_before_upload() -> None:
    """Every push verifies against history and publishes only the checked RPC packages."""
    pipeline = yaml.safe_load((_WORKFLOWS[0].parent / "ci-pipeline.yml").read_text("utf-8"))
    steps = pipeline["jobs"]["build"]["steps"]
    assert steps[0]["with"]["fetch-depth"] == 0
    verify = next(step for step in steps if step.get("run") == "make grpc-check")
    base = verify["env"]["GRPC_BASE"]
    assert "github.event.pull_request.base.sha" in base
    assert "github.event.before" in base
    assert "github.event.repository.default_branch" in base
    upload = next(
        step for step in steps if step.get("uses", "").startswith("actions/upload-artifact@")
    )
    assert steps.index(verify) < steps.index(upload)
    assert verify["env"]["GRPC_DIST"] + "/" in upload["with"]["path"].splitlines()


def test_pipeline_scopes_cancellation_to_one_pull_request() -> None:
    """Two contributors can use the same branch name without cancelling each other's CI."""
    workflow = yaml.safe_load(
        (_WORKFLOWS[0].parent / "ci-pipeline.yml").read_text(encoding="utf-8")
    )
    assert workflow["concurrency"] == {
        "group": (
            "${{ github.workflow }}-${{ github.event_name }}-"
            "${{ github.event.pull_request.number || github.run_id }}"
        ),
        "cancel-in-progress": True,
    }
